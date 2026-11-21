"""V3.22: prepare DC1/CC1 demo in one command after V3.19/20/21.

Dry run:   py scripts/fix_dc1_demo_nikhil_v322.py
Apply:     py scripts/fix_dc1_demo_nikhil_v322.py --apply --confirm DC1/CC1

Does NOT overwrite other farmers' names, milk, bills, or bank details. The existing
CSV is backed up and only DEMO-NIKHIL's phone is edited. Development only.
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.database import SessionLocal, engine
from app.models import (CenterFarmer, Customer, Dairy, DairyMembership,
                        FarmerMasterProfile, PlatformAdministrator, User, V3FarmerLogin)
from app.routes.onboarding import deactivate_farmer_login
from app.services.audit import record_audit
from scripts import seed_register_farmers, setup_dc1_cc1_demo

DAIRY = 'DC1'
CENTER = 'CC1'
PHONES = {'DEMO-NIKHIL': '8805926634', 'DEMO-02': '7020444988'}
NAME = 'Nikhil Repale'


def updated_rows(csv_path):
    original = seed_register_farmers.read_seed_csv(csv_path)
    occurrences = {code: sum(x.code == code for x in original) for code in PHONES}
    if occurrences != {code: 1 for code in PHONES}:
        raise ValueError('Seed CSV must contain exactly one DEMO-NIKHIL and DEMO-02 row')
    updated = [replace(row, phone=PHONES[row.code], name=NAME if row.code == 'DEMO-NIKHIL' else row.name)
               if row.code in PHONES else row for row in original]
    phones = [row.phone for row in updated if row.phone]
    if len(phones) != len(set(phones)):
        raise ValueError('A photo-register farmer already uses a demo phone in the CSV; review CSV first')
    if len(updated) < 57:
        raise ValueError('Seed CSV has fewer than the expected 55 photo rolls and 2 demos')
    return original, updated


def account_guard(db, dairy_id, farmer, user):
    """Never repurpose a staff login, platform admin, or a different dairy's user."""
    if db.query(PlatformAdministrator.id).filter_by(user_id=user.id).first():
        raise ValueError(f'Phone for roll {farmer.code} has platform-admin privileges; stop')
    memberships = db.query(DairyMembership).filter_by(user_id=user.id).all()
    links = db.query(V3FarmerLogin).filter_by(user_id=user.id).all()
    if (len(memberships) != 1 or memberships[0].dairy_id != dairy_id
            or memberships[0].role != 'FARMER'
            or len(links) != 1 or links[0].dairy_id != dairy_id
            or links[0].farmer_id != farmer.id):
        raise ValueError(f'Phone for roll {farmer.code} belongs to another or staff account; stop')
    return links[0]


def plan(db, csv_path):
    dairy, center = setup_dc1_cc1_demo.locate(db)
    original, updated = updated_rows(csv_path)
    if dairy.dairy_code != DAIRY or center.code != CENTER:
        raise ValueError('Expected DC1/CC1 only')
    existing = {x.code: x for x in db.query(Customer).filter_by(dairy_id=dairy.id).all()}
    releases, changes = [], []
    for code, phone in PHONES.items():
        target = existing.get(code)
        matches = db.query(Customer).filter_by(dairy_id=dairy.id, phone=phone, active=True).all()
        holders = [x for x in matches if x.code != code]
        if len(holders) > 1:
            raise ValueError(f'Phone ending {phone[-4:]} has several active farmer holders; stop')
        linked = db.query(User).filter_by(phone=phone).one_or_none()
        if holders:
            holder = holders[0]
            if linked:
                account_guard(db, dairy.id, holder, linked)
            releases.append((holder, phone, linked))
        elif linked:
            # A legitimate existing login for the target demo is fine.
            if target is None:
                raise ValueError(f'Phone ending {phone[-4:]} is registered to another user; stop')
            account_guard(db, dairy.id, target, linked)
        if target and (target.phone or '') != phone:
            previous_links = db.query(V3FarmerLogin).filter_by(dairy_id=dairy.id, farmer_id=target.id).all()
            if len(previous_links) > 1:
                raise ValueError(f'Unexpected multiple logins for {code}; stop')
            old_user = db.get(User, previous_links[0].user_id) if previous_links else None
            if old_user:
                account_guard(db, dairy.id, target, old_user)
            changes.append((target, phone, old_user, previous_links[0] if previous_links else None))
    return dairy, center, original, updated, releases, changes


def update_existing_csv(path: Path, new_phone: str) -> Path | None:
    """Keep the user's other CSV edits; make a backup instead of a Git CSV hunk."""
    with path.open('r', newline='', encoding='utf-8-sig') as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames
        rows = list(reader)
    if not headers or 'code' not in headers or 'phone' not in headers:
        raise ValueError('CSV missing code/phone headings')
    selected = [r for r in rows if (r.get('code') or '').strip().upper() == 'DEMO-NIKHIL']
    if len(selected) != 1:
        raise ValueError('CSV has no unique DEMO-NIKHIL entry')
    row = selected[0]
    if (row.get('phone') or '').strip() == new_phone and (row.get('name') or '').strip() == NAME:
        return None
    row['phone'] = new_phone
    row['name'] = NAME
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    backup = path.with_name(path.name + f'.backup-{stamp}')
    shutil.copy2(path, backup)
    temp = None
    try:
        with tempfile.NamedTemporaryFile('w', newline='', encoding='utf-8-sig',
                                         dir=path.parent, prefix='.register-seed-',
                                         suffix='.tmp', delete=False) as fh:
            temp = Path(fh.name)
            writer = csv.DictWriter(fh, fieldnames=headers)
            writer.writeheader()
            writer.writerows(rows)
        os.replace(temp, path)
    finally:
        if temp and temp.exists():
            temp.unlink()
    return backup



def attach_unassigned_existing(db, dairy, center, entries):
    """Expose pre-existing photo-roll farmers in CC1 without moving other centers."""
    by_code = {f.code: f for f in db.query(Customer).filter_by(dairy_id=dairy.id).all()}
    attached, profiles, elsewhere = 0, 0, []
    for item in entries:
        farmer = by_code.get(item.code)
        if farmer is None:
            continue
        assignment = db.query(CenterFarmer).filter_by(dairy_id=dairy.id, farmer_id=farmer.id).first()
        if assignment is None:
            db.add(CenterFarmer(dairy_id=dairy.id, center_id=center.id, farmer_id=farmer.id))
            attached += 1
        elif assignment.center_id != center.id:
            elsewhere.append(farmer.code)
            continue
        profile = db.query(FarmerMasterProfile).filter_by(dairy_id=dairy.id, farmer_id=farmer.id).first()
        if profile is None:
            db.add(FarmerMasterProfile(dairy_id=dairy.id, farmer_id=farmer.id,
                                       milk_category=item.milk_category,
                                       bachat_per_litre=item.bachat_per_litre, verified=False))
            profiles += 1
    db.flush()
    return {'unassigned_existing_added_to_cc1': attached,
            'missing_profiles_created': profiles,
            'already_assigned_elsewhere': elsewhere}


def perform(db, *, csv_path=None, apply=False, confirm='', environment=None,
            collector_password=None, include_activity=True, show_report=True):
    csv_path = Path(csv_path or seed_register_farmers.DEFAULT_CSV)
    dairy, center, original, updated, releases, changes = plan(db, csv_path)
    output = {
        'dairy': dairy.dairy_code, 'center': center.code,
        'csv_rows': len(updated),
        'photographed_rolls': sum(not x.demo for x in updated),
        'demo_phones': {x.code: x.phone for x in updated if x.demo},
        'csv_will_change': [(x.code, x.phone, y.phone) for x, y in zip(original, updated) if x != y],
        'phone_releases': [(f.code, p[-4:]) for f, p, _u in releases],
        'existing_demo_updates': [(f.code, p[-4:]) for f, p, _u, _l in changes],
        'applied': False,
    }
    if not apply:
        return output
    if (environment or os.getenv('DAIRYAI_ENV', 'production')).lower().strip() != 'development':
        raise ValueError('DAIRYAI_ENV=development is required; never use against production')
    if confirm != 'DC1/CC1':
        raise ValueError('Use --confirm DC1/CC1 after inspecting the preview and backing up your DB')
    # Update only this one cell and preserve the user's CSV modifications.
    backup = update_existing_csv(csv_path, PHONES['DEMO-NIKHIL'])
    output['csv_backup'] = str(backup) if backup else 'unchanged'
    try:
        for holder, phone, user in releases:
            deactivate_farmer_login(db, dairy.id, holder.id)
            holder.phone = ''
            if holder.whatsapp_phone == phone:
                holder.whatsapp_phone = None
            if user:
                user.active = False
                user.phone = None
            record_audit(db, dairy.id, None, 'demo_phone_released', 'customer', holder.id,
                         {'target_last4': phone[-4:], 'reason': 'DC1/CC1 explicit demo preparation'})
        for farmer, new_phone, old_user, link in changes:
            old_phone = farmer.phone or ''
            deactivate_farmer_login(db, dairy.id, farmer.id)
            if link:
                db.delete(link)
            if old_user:
                old_user.active = False
                old_user.phone = None
            farmer.phone = new_phone
            farmer.active = True
            if farmer.whatsapp_phone == old_phone:
                farmer.whatsapp_phone = new_phone
            record_audit(db, dairy.id, None, 'demo_phone_updated', 'customer', farmer.id,
                         {'old_last4': old_phone[-4:], 'new_last4': new_phone[-4:]})
        nikhil = db.query(Customer).filter_by(dairy_id=dairy.id, code='DEMO-NIKHIL').first()
        if nikhil:
            nikhil.name = NAME
        attachment = attach_unassigned_existing(db, dairy, center, updated)
        db.commit()
    except Exception:
        db.rollback()
        raise
    # V3.20 already knows how to create the complete farmer list and sample activity.
    # Avoid duplicating or altering the existing seeding implementation.
    setup_dc1_cc1_demo.setup(db, apply=True, environment='development',
                            password=collector_password or os.getenv('DEMO_COLLECTOR_PASSWORD') or None,
                            no_activity=not include_activity)
    output.update(attachment)
    output['applied'] = True
    if show_report:
        setup_dc1_cc1_demo.report(db, dairy, center)
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Update CSV/DB and run V3.20 setup; preview by default')
    parser.add_argument('--confirm', default='', help='Exact phrase DC1/CC1 required to modify the database')
    parser.add_argument('--no-activity', action='store_true', help='Create farmers/logins only')
    args = parser.parse_args(argv)
    try:
        print('Database:', engine.url.render_as_string(hide_password=True))
        with SessionLocal() as db:
            result = perform(db, apply=args.apply, confirm=args.confirm,
                             include_activity=not args.no_activity)
        for key, value in result.items():
            print(f'{key}: {value}')
        if not args.apply:
            print('DRY RUN only. Back up DB, then add --apply --confirm DC1/CC1.')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Demo setup blocked: {exc}\n')


if __name__ == '__main__':
    main()
