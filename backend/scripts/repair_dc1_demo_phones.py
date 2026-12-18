"""Preview or explicitly release phone conflicts for DC1/CC1 demo accounts.

Only for development databases, with owner approval for test records.
Does not delete farmer, milk, billing or bank records.
"""
from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from app.database import SessionLocal, engine
from app.models import Customer, Dairy, DairyCenter, DairyMembership, PlatformAdministrator, User, V3FarmerLogin
from app.routes.onboarding import deactivate_farmer_login
from app.services.audit import record_audit
from scripts.seed_register_farmers import DEFAULT_CSV, read_seed_csv

DAIRY_CODE = 'DC1'
CENTER_CODE = 'CC1'
EXPECTED_DEMOS = {'DEMO-NIKHIL': '8805926634', 'DEMO-02': '7020444988'}


@dataclass(frozen=True)
class Release:
    target: str
    phone: str
    farmer_id: int
    current_roll: str
    user_id: int | None


def plan(db):
    dairy = db.query(Dairy).filter_by(dairy_code=DAIRY_CODE, active=True).one_or_none()
    if dairy is None:
        raise ValueError('Active DC1 dairy is missing')
    center = db.query(DairyCenter).filter_by(dairy_id=dairy.id, code=CENTER_CODE, active=True).one_or_none()
    if center is None:
        raise ValueError('Active center CC1 in DC1 is missing')
    demos = {r.code: r.phone for r in read_seed_csv(DEFAULT_CSV) if r.demo}
    if demos != EXPECTED_DEMOS:
        raise ValueError('Demo phone numbers in CSV were modified; review them before proceeding')
    releases = []
    for code, phone in EXPECTED_DEMOS.items():
        target = db.query(Customer).filter_by(dairy_id=dairy.id, code=code).one_or_none()
        if target and (target.phone or '') != phone:
            raise ValueError(f'{code} exists with a different phone: resolve that record manually')
        owners = db.query(Customer).filter_by(dairy_id=dairy.id, phone=phone, active=True).all()
        others = [c for c in owners if c.code != code]
        if len(others) > 1:
            raise ValueError(f'Multiple existing farmers use phone ending {phone[-4:]}; resolve manually')
        holder = others[0] if others else None
        users = db.query(User).filter_by(phone=phone).all()
        if len(users) > 1:
            raise ValueError(f"Phone ending {phone[-4:]} is used by multiple role accounts; resolve manually")
        user = users[0] if users else None
        if user:
            # Do not modify another dairy's user or an owner/manager/collector.
            memberships = db.query(DairyMembership).filter_by(user_id=user.id).all()
            links = db.query(V3FarmerLogin).filter_by(user_id=user.id).all()
            privileged = db.query(PlatformAdministrator.id).filter_by(user_id=user.id).first()
            expected_farmer = holder or target
            if (expected_farmer is None or privileged or len(memberships) != 1
                    or memberships[0].dairy_id != dairy.id or memberships[0].role != 'FARMER'
                    or len(links) != 1 or links[0].dairy_id != dairy.id
                    or links[0].farmer_id != expected_farmer.id):
                raise ValueError(
                    f'Phone ending {phone[-4:]} is used by another or privileged login; '
                    'stop and resolve manually. No accounts were changed.')
        if holder:
            releases.append(Release(code, phone, holder.id, holder.code, user.id if user else None))
    return dairy, center, releases


def release_demo_phones(db, *, apply=False, confirm='', environment=None):
    dairy, center, releases = plan(db)
    result = {'dairy': dairy.dairy_code, 'center': center.code,
              'release_count': len(releases),
              'conflicts': [dict(target=r.target, current_roll=r.current_roll,
                                 phone_last4=r.phone[-4:], linked_login=bool(r.user_id))
                            for r in releases], 'applied': False}
    if not apply:
        return result
    if (environment or os.getenv('DAIRYAI_ENV', 'production')).strip().lower() != 'development':
        raise ValueError('Must set DAIRYAI_ENV=development before modifying test accounts')
    if confirm != 'DC1/CC1':
        raise ValueError('Explicit confirmation required: --confirm DC1/CC1')
    try:
        for item in releases:
            old = db.query(Customer).filter_by(dairy_id=dairy.id, id=item.farmer_id, phone=item.phone).one()
            # Cancels old role, invites, OTP challenges and refresh sessions.
            # Old JWTs fail active membership checks.
            deactivate_farmer_login(db, dairy.id, old.id)
            old.phone = ''
            if old.whatsapp_phone == item.phone:
                old.whatsapp_phone = None
            if item.user_id is not None:
                user = db.query(User).filter_by(id=item.user_id, phone=item.phone).one()
                user.phone = None
                user.active = False
            record_audit(db, dairy.id, None, 'demo_phone_released', 'customer', old.id,
                         {'target_demo_code': item.target, 'phone_last4': item.phone[-4:],
                          'reason': 'explicit development-only reassignment'})
        db.commit()
    except Exception:
        db.rollback()
        raise
    result['applied'] = True
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Modify contacts after review; preview by default')
    parser.add_argument('--confirm', default='', help='Exact text DC1/CC1 required for --apply')
    args = parser.parse_args(argv)
    try:
        print('Database:', engine.url.render_as_string(hide_password=True))
        with SessionLocal() as db:
            result = release_demo_phones(db, apply=args.apply, confirm=args.confirm)
        print('Dairy / center:', result['dairy'], '/', result['center'])
        for conflict in result['conflicts']:
            print('Phone ending', conflict['phone_last4'], ': existing roll',
                  conflict['current_roll'], '→', conflict['target'],
                  '; active user linked:', conflict['linked_login'])
        if result['applied']:
            print('Released', result['release_count'], 'test number(s). Now run: py scripts/setup_dc1_cc1_demo.py --apply')
        elif result['release_count']:
            print('DRY RUN: no changes. If verified demo data, back up DB and run --apply --confirm DC1/CC1')
        else:
            print('No conflicts. Run: py scripts/setup_dc1_cc1_demo.py --apply')
    except (ValueError, OSError) as exc:
        parser.exit(2, f'Phone conflict repair blocked: {exc}\n')


if __name__ == '__main__':
    main()
