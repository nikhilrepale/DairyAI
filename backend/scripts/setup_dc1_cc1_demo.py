"""DC1/CC1 demo bootstrap (V3.20), add-only and idempotent.

Adds photographed roll numbers, separate farmer OTP test accounts, one collector
password login, illustrative milk records and in-app notices. Never deletes,
reassigns or finalizes financial transactions. Development databases ONLY.

Run from repo root: python backend/scripts/setup_dc1_cc1_demo.py --apply
"""
from __future__ import annotations

import argparse
import csv
import os
import secrets
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.database import SessionLocal
from app.models import (
    CenterCollector, CenterFarmer, Customer, Dairy, DairyBroadcast,
    DairyBroadcastRecipient, DairyCenter, DairyMembership, BillingPeriod, User,
    V3MilkCollection, V3Notification, V3OutboxEvent,
)
from app.security import hash_password
from scripts.seed_register_farmers import DEFAULT_CSV, read_seed_csv, seed

DAIRY_CODE = 'DC1'
CENTER_CODE = 'CC1'
COLLECTOR_EMAIL = 'dc1-demo-collector@example.invalid'
COLLECTOR_NAME = 'DC1 Demo Collector'
MARKER = '[DEMO-V320]'


def locate(db):
    dairy = db.query(Dairy).filter_by(dairy_code=DAIRY_CODE, active=True).one_or_none()
    if dairy is None:
        raise ValueError('Active dairy DC1 not found. Create DC1 first; no other dairy will be touched.')
    center = db.query(DairyCenter).filter_by(dairy_id=dairy.id, code=CENTER_CODE, active=True).one_or_none()
    if center is None:
        raise ValueError('Active center CC1 not found inside DC1. Create CC1 first.')
    return dairy, center


def ensure_collector(db, dairy, center, password=None, rotate=False):
    """Create a password collector for the current collector-fast.html login screen."""
    user = db.query(User).filter_by(email=COLLECTOR_EMAIL).one_or_none()
    if user:
        member = db.query(DairyMembership).filter_by(dairy_id=dairy.id, user_id=user.id, role='COLLECTOR', active=True).one_or_none()
        assigned = db.query(CenterCollector).filter_by(dairy_id=dairy.id, user_id=user.id, center_id=center.id).one_or_none()
        if not user.active or not member or not assigned:
            raise ValueError('Demo collector email already exists with different access; resolve manually.')
        if rotate:
            if not password or len(password) < 12:
                raise ValueError('Set DEMO_COLLECTOR_PASSWORD (12+ chars) to rotate password')
            user.password_hash = hash_password(password)
            db.commit()
        return user, False, None
    if rotate:
        raise ValueError('--reset-collector-password requires an existing demo collector')
    generated = password is None
    if not password:
        password = secrets.token_urlsafe(24)
    if len(password) < 12:
        raise ValueError('DEMO_COLLECTOR_PASSWORD must be 12 or more characters')
    user = User(name=COLLECTOR_NAME, email=COLLECTOR_EMAIL,
                password_hash=hash_password(password), active=True)
    db.add(user)
    db.flush()
    db.add(DairyMembership(dairy_id=dairy.id, user_id=user.id, role='COLLECTOR', active=True))
    db.add(CenterCollector(dairy_id=dairy.id, center_id=center.id, user_id=user.id))
    db.commit()
    return user, True, password if generated else None


def sample_specs(farmers, target_day):
    """A few illustrative collections for each farmer; richer demo for two test logins."""
    for idx, farmer in enumerate(farmers):
        for shift in ('morning', 'evening'):
            yield farmer, target_day, shift, Decimal(5 + idx % 9) + Decimal(idx % 7) / 10
        if farmer.code in {'DEMO-NIKHIL', 'DEMO-02'}:
            for offset in range(1, 5):
                for shift in ('morning', 'evening'):
                    yield farmer, target_day - timedelta(days=offset), shift, Decimal(6 + idx % 6) + Decimal(offset) / 10


def seed_activity(db, dairy, center, collector, day, allowed_codes):
    """Seed only RECEIVED/Check records; never invent quality, price or a payout."""
    farmers = (db.query(Customer).join(CenterFarmer, CenterFarmer.farmer_id == Customer.id)
               .filter(Customer.dairy_id == dairy.id, Customer.active.is_(True),
                       CenterFarmer.dairy_id == dairy.id, CenterFarmer.center_id == center.id,
                       Customer.code.in_(allowed_codes))
               .order_by(Customer.code).all())
    created = 0
    for farmer, collection_date, shift, litres in sample_specs(farmers, day):
        # No collision with an already recorded farmer/shift entry, regardless of origin.
        existing = db.query(V3MilkCollection.id).filter_by(
            dairy_id=dairy.id, farmer_id=farmer.id, collection_date=collection_date,
            shift=shift, milk_type='cow').first()
        if existing:
            continue
        record = V3MilkCollection(
            dairy_id=dairy.id, center_id=center.id, farmer_id=farmer.id,
            collector_id=collector.id, collection_date=collection_date,
            shift=shift, milk_type='cow', quantity_litres=litres,
            client_request_id=f'demo-v320-{farmer.id}-{collection_date.isoformat()}-{shift}',
            state='RECEIVED', delivery_state='CHECK')
        db.add(record)
        db.flush()
        note = V3Notification(
            dairy_id=dairy.id, farmer_id=farmer.id, collection_id=record.id,
            kind='MILK_COLLECTED', title='नमुना दूध संकलन',
            message=f'{MARKER} {shift}: {litres} L. FAT/SNF तपासणी बाकी.')
        db.add(note)
        db.flush()
        db.add(V3OutboxEvent(dairy_id=dairy.id, notification_id=note.id,
                             event_type='MILK_COLLECTED', attempts=0))
        created += 1
    db.commit()
    return created


def seed_message(db, dairy, center):
    if db.query(DairyBroadcast.id).filter_by(
            dairy_id=dairy.id, message=f'{MARKER} स्वागत! ही केवळ चाचणी सूचना आहे.').first():
        return False
    owner = (db.query(User).join(DairyMembership, DairyMembership.user_id == User.id)
             .filter(DairyMembership.dairy_id == dairy.id,
                     DairyMembership.role == 'OWNER', DairyMembership.active.is_(True),
                     User.active.is_(True)).first())
    if owner is None:
        return False
    event = DairyBroadcast(dairy_id=dairy.id, center_id=center.id, created_by=owner.id,
                           message=f'{MARKER} स्वागत! ही केवळ चाचणी सूचना आहे.')
    db.add(event)
    db.flush()
    ids = db.query(CenterFarmer.farmer_id).filter_by(dairy_id=dairy.id, center_id=center.id).all()
    db.add_all(DairyBroadcastRecipient(dairy_id=dairy.id, broadcast_id=event.id, farmer_id=fid)
               for (fid,) in ids)
    # Current farmer UI displays V3Notification but does not yet load the
    # broadcast inbox endpoint. Mirror the DEMO greeting into that UI, tied
    # only to records generated by this script, without affecting real milk.
    for (fid,) in ids:
        collection = (db.query(V3MilkCollection).filter(
            V3MilkCollection.dairy_id == dairy.id,
            V3MilkCollection.farmer_id == fid,
            V3MilkCollection.client_request_id.like('demo-v320-%'))
            .order_by(V3MilkCollection.id.desc()).first())
        if not collection:
            continue
        note = V3Notification(dairy_id=dairy.id, farmer_id=fid,
                              collection_id=collection.id, kind='OWNER_MESSAGE',
                              title='डेअरी स्वागत संदेश',
                              message=f'{MARKER} स्वागत! ही केवळ चाचणी सूचना आहे.')
        db.add(note)
        db.flush()
        db.add(V3OutboxEvent(dairy_id=dairy.id, notification_id=note.id,
                             event_type='OWNER_MESSAGE', attempts=0))
    db.commit()
    return True


def report(db, dairy, center, csv_path=None):
    farmers = (db.query(Customer).join(CenterFarmer, CenterFarmer.farmer_id == Customer.id)
               .filter(Customer.dairy_id == dairy.id, CenterFarmer.dairy_id == dairy.id,
                       CenterFarmer.center_id == center.id)
               .order_by(Customer.code).all())
    print(f'\nDairy {DAIRY_CODE} / Center {CENTER_CODE}: {len(farmers)} assigned farmer records')
    print('ROLL             NAME                              PHONE         MILK ENTRIES')
    lines = []
    for farmer in farmers:
        count = db.query(V3MilkCollection.id).filter_by(dairy_id=dairy.id, farmer_id=farmer.id).count()
        print(f'{farmer.code[:15]:15}  {farmer.name[:32]:32}  {(farmer.phone or "-")[:13]:13}  {count}')
        lines.append({'roll': farmer.code, 'name': farmer.name, 'phone': farmer.phone or '',
                      'center': center.code, 'milk_entries': count})
    if csv_path:
        path = Path(csv_path)
        if path.exists():
            raise ValueError(f'Report already exists: {path}. Choose another --export-csv path.')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('w', newline='', encoding='utf-8-sig') as out:
            writer = csv.DictWriter(out, fieldnames=['roll', 'name', 'phone', 'center', 'milk_entries'])
            writer.writeheader()
            writer.writerows(lines)
        print(f'Report exported: {path}')
    print(f'Unapproved V3 milk records in CC1: {db.query(V3MilkCollection.id).filter_by(dairy_id=dairy.id, center_id=center.id, state="RECEIVED").count()}')
    print(f'In-app farmer notifications in DC1: {db.query(V3Notification.id).filter_by(dairy_id=dairy.id).count()}')
    print('Interface URLs: /ecosystem/farmer.html | /ecosystem/collector.html | /ecosystem/owner.html')
    return lines


def setup(db, *, apply=False, demo_day=None, password=None, rotate=False, no_activity=False, environment=None):
    dairy, center = locate(db)
    rows = read_seed_csv(DEFAULT_CSV)
    # Preflight including CSV, centers, phones, and existing demo identities.
    preview = seed(db, DAIRY_CODE, rows, default_center_code=CENTER_CODE, apply=False)
    if not apply:
        print('DRY RUN: no database changes. Use --apply to create demo records.')
        print(preview)
        return preview
    env = (environment or os.getenv('DAIRYAI_ENV', 'production')).strip().lower()
    if env != 'development':
        raise ValueError('Refusing to seed: set DAIRYAI_ENV=development for a private demo database.')
    if not no_activity:
        frozen = db.query(BillingPeriod.id).filter_by(
            dairy_id=dairy.id, status='FINALIZED').first()
        if frozen:
            print('NOTICE: DC1 contains finalized billing terms. Demo V3 records are separate and will NOT change those bills.')
    existing_codes = {r[0] for r in db.query(Customer.code).filter_by(dairy_id=dairy.id).all()}
    result = seed(db, DAIRY_CODE, rows, default_center_code=CENTER_CODE,
                  apply=True, provision_demo_login=True, env=env)
    collector, created, one_time_secret = ensure_collector(db, dairy, center, password=password, rotate=rotate)
    # Protect genuine preexisting farmers: seed illustrative entries only for new
    # records plus the dedicated DEMO-* accounts, never for unrelated history.
    allowed = {r.code for r in rows if r.code not in existing_codes or r.demo}
    made = 0 if no_activity else seed_activity(db, dairy, center, collector, demo_day or date.today(), allowed)
    message = False if no_activity else seed_message(db, dairy, center)
    result.update({'collector_created': created, 'collector_email': COLLECTOR_EMAIL,
                   'sample_milk_created': made, 'welcome_message_created': message})
    print('\nDEMO SEED COMPLETE: ', result)
    if one_time_secret:
        print('COPY THIS NEW COLLECTOR PASSWORD NOW (shown once):', one_time_secret)
    if not os.getenv('OTP_DEV_ECHO') == '1':
        print('Farmer OTP preview is OFF. Set OTP_DEV_ECHO=1 in private development only.')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Write missing demo data (default: preview only)')
    parser.add_argument('--report', action='store_true', help='Print all CC1 farmers and milk entry counts')
    parser.add_argument('--export-csv', type=Path, help='Export farmer report to a NEW private CSV path')
    parser.add_argument('--date', type=date.fromisoformat, help='Demo milk date YYYY-MM-DD (default: today)')
    parser.add_argument('--no-activity', action='store_true', help='Seed farmers/login only, no sample milk or message')
    parser.add_argument('--reset-collector-password', action='store_true', help='Requires DEMO_COLLECTOR_PASSWORD')
    args = parser.parse_args(argv)
    try:
        with SessionLocal() as db:
            if args.apply or not args.report:
                setup(db, apply=args.apply, demo_day=args.date, no_activity=args.no_activity,
                      password=os.getenv('DEMO_COLLECTOR_PASSWORD') or None,
                      rotate=args.reset_collector_password)
            if args.report or args.apply or args.export_csv:
                dairy, center = locate(db)
                report(db, dairy, center, args.export_csv)
    except (ValueError, OSError) as err:
        parser.exit(2, f'Demo setup blocked: {err}\n')


if __name__ == '__main__':
    main()
