"""Idempotent, dairy-scoped CSV seed from the two user-supplied register photographs.

Dry-run by default. The photographs show *roll numbers*, not reliable names,
phone numbers or milk categories. The CSV therefore contains editable placeholders.
The two explicit demo users are separate from real register rolls.
"""
from __future__ import annotations

import argparse
import csv
import os
import re
import secrets
import sys
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

# Supports: python backend/scripts/seed_register_farmers.py from repository root.
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models import (CenterFarmer, Customer, Dairy, DairyCenter,
                        DairyMembership, FarmerMasterProfile, User, V3FarmerLogin)
from app.security import hash_password

DEFAULT_CSV = BACKEND_DIR / 'data' / 'register_farmers_seed.csv'
CATEGORIES = {'COW1', 'COW2', 'BUFFALO'}
PHONE_RE = re.compile(r'^[6-9]\d{9}$')


@dataclass(frozen=True)
class SeedRow:
    code: str
    name: str
    phone: str
    village: str
    milk_category: str
    bachat_per_litre: Decimal
    center_code: str
    demo: bool


def read_seed_csv(path: str | Path) -> list[SeedRow]:
    path = Path(path)
    with path.open('r', newline='', encoding='utf-8-sig') as fh:
        reader = csv.DictReader(fh)
        required = {'code', 'name', 'phone', 'village', 'milk_category', 'bachat_per_litre', 'center_code'}
        if not reader.fieldnames or not required.issubset(reader.fieldnames):
            raise ValueError(f'CSV must contain: {", ".join(sorted(required))}')
        rows = list(reader)
    if not rows or len(rows) > 1000:
        raise ValueError('CSV must contain between 1 and 1000 farmers')
    out = []
    codes, phones = set(), set()
    for lineno, row in enumerate(rows, 2):
        code = (row.get('code') or '').strip().upper()
        name = (row.get('name') or '').strip()
        phone = (row.get('phone') or '').strip()
        village = (row.get('village') or '').strip()
        category = (row.get('milk_category') or '').strip().upper()
        center = (row.get('center_code') or '').strip().upper()
        try:
            saving = Decimal((row.get('bachat_per_litre') or '0').strip())
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f'CSV line {lineno}: invalid bachat_per_litre') from exc
        if not 1 <= len(code) <= 30 or not 2 <= len(name) <= 120 or len(village) > 100:
            raise ValueError(f'CSV line {lineno}: invalid code, name or village')
        if code in codes:
            raise ValueError(f'CSV line {lineno}: duplicate roll code {code}')
        if category not in CATEGORIES or not saving.is_finite() or saving < 0 or saving > 100:
            raise ValueError(f'CSV line {lineno}: unsupported milk category or bachat rate')
        if phone and not PHONE_RE.fullmatch(phone):
            raise ValueError(f'CSV line {lineno}: invalid phone number')
        if phone and phone in phones:
            raise ValueError(f'CSV line {lineno}: duplicate phone number')
        if len(center) > 32:
            raise ValueError(f'CSV line {lineno}: center code too long')
        codes.add(code)
        if phone:
            phones.add(phone)
        out.append(SeedRow(code, name, phone, village, category, saving, center,
                           code.startswith('DEMO-')))
    return out


def seed(db, dairy_code: str, records: list[SeedRow], *, default_center_code: str = '',
         apply: bool = False, provision_demo_login: bool = False, env: str | None = None) -> dict:
    """Validate all rows first, then commit once; do not overwrite existing farmers.

    Provisioning demo authentication requires explicit opt-in AND development mode;
    the real OTP backend will issue fresh one-time codes upon sign-in.
    """
    env = (env or os.getenv('DAIRYAI_ENV', 'production')).strip().lower()
    if provision_demo_login and (not apply or env != 'development'):
        raise ValueError('Demo-login provisioning requires --apply and DAIRYAI_ENV=development')
    dairy = db.query(Dairy).filter(Dairy.dairy_code == dairy_code.strip().upper(),
                                   Dairy.active.is_(True)).one_or_none()
    if dairy is None:
        raise ValueError(f'Active dairy {dairy_code!r} not found; create/select a dairy first')
    existing_centers = db.query(DairyCenter).filter_by(dairy_id=dairy.id, active=True).all()
    centers = {c.code.upper(): c for c in existing_centers}
    default_center = default_center_code.strip().upper()
    if default_center and default_center not in centers:
        raise ValueError(f'Center {default_center} does not exist in this dairy')
    if not default_center and len(centers) == 1:
        default_center = next(iter(centers))
    known = {c.code.upper(): c for c in db.query(Customer).filter_by(dairy_id=dairy.id).all()}
    existing_phones = {c.phone: c for c in db.query(Customer).filter(
        Customer.dairy_id == dairy.id, Customer.active.is_(True), Customer.phone.isnot(None), Customer.phone != '').all()}
    prepared = []
    existing_demo_logins = []
    for item in records:
        candidate_center = item.center_code or default_center
        if not candidate_center or candidate_center not in centers:
            raise ValueError(f'No valid center for roll {item.code}. Set --center-code or CSV center_code')
        previous = known.get(item.code)
        if previous is not None:
            # Do not silently remap a known farmer to a new phone, account, or center.
            if item.demo and (previous.phone or '') != item.phone:
                raise ValueError(f'Existing demo code {item.code} has a different phone; stop and review manually')
            if provision_demo_login and item.demo:
                linked = db.query(V3FarmerLogin).filter_by(dairy_id=dairy.id, farmer_id=previous.id).first()
                if linked is None:
                    existing_demo_logins.append((item, previous))
            continue
        if item.phone and item.phone in existing_phones:
            raise ValueError(f'Phone for {item.code} already belongs to another farmer; stop and review')
        if provision_demo_login and item.demo:
            user = db.query(User).filter_by(phone=item.phone).first()
            if user is not None:
                raise ValueError(f'Existing global user for {item.code}; do not silently repurpose an account')
        prepared.append((item, centers[candidate_center]))
    if existing_demo_logins:
        for item, _farmer in existing_demo_logins:
            if db.query(User).filter_by(phone=item.phone).first():
                raise ValueError(f'User for {item.code} already exists; resolve account linkage manually')
    report = {'dairy': dairy.dairy_code, 'csv_rows': len(records), 'already_present': len(records) - len(prepared),
              'to_create': len(prepared), 'created': 0, 'demo_logins_pending': len(existing_demo_logins) + sum(1 for item, _ in prepared if item.demo and provision_demo_login), 'demo_logins_created': 0,
              'mode': 'apply' if apply else 'dry_run', 'note': 'No milk, FAT, SNF or financial amounts are seeded'}
    if not apply:
        return report
    try:
        for item, center in prepared:
            farmer = Customer(dairy_id=dairy.id, code=item.code, name=item.name,
                              phone=item.phone, village=item.village, active=True)
            db.add(farmer)
            db.flush()
            db.add(CenterFarmer(dairy_id=dairy.id, center_id=center.id, farmer_id=farmer.id))
            db.add(FarmerMasterProfile(dairy_id=dairy.id, farmer_id=farmer.id,
                                       milk_category=item.milk_category,
                                       bachat_per_litre=item.bachat_per_litre,
                                       verified=False))
            if provision_demo_login and item.demo:
                existing_demo_logins.append((item, farmer))
            report['created'] += 1
        for item, farmer in existing_demo_logins:
            # Random unusable-to-guess password; do not print or store it. Sign in via SMS OTP.
            user = User(name=item.name, phone=item.phone,
                        password_hash=hash_password(secrets.token_urlsafe(48)), active=True)
            db.add(user)
            db.flush()
            db.add(DairyMembership(dairy_id=dairy.id, user_id=user.id, role='FARMER', active=True))
            db.add(V3FarmerLogin(dairy_id=dairy.id, user_id=user.id, farmer_id=farmer.id))
            report['demo_logins_created'] += 1
        db.commit()
    except Exception:
        db.rollback()
        raise
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dairy-code', required=True, help='Existing dairy code (required for tenant safety)')
    parser.add_argument('--center-code', default='', help='Existing collection center to assign all new farmers')
    parser.add_argument('--csv', type=Path, default=DEFAULT_CSV, help='CSV with editable names, villages, categories')
    parser.add_argument('--apply', action='store_true', help='Actually insert new rows (default: dry-run)')
    parser.add_argument('--provision-demo-login', action='store_true', help='Development-only: enable OTP for the two demos')
    args = parser.parse_args(argv)
    try:
        rows = read_seed_csv(args.csv)
        with SessionLocal() as db:
            result = seed(db, args.dairy_code, rows, default_center_code=args.center_code,
                          apply=args.apply, provision_demo_login=args.provision_demo_login)
        for key, value in result.items():
            print(f'{key}: {value}')
        if not args.apply:
            print('DRY RUN ONLY. Pass --apply after checking CSV, roll IDs and center.')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Seed blocked: {exc}\n')


if __name__ == '__main__':
    main()
