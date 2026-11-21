"""Read-only checks for local DC1/CC1 farmer and collector sign-in configuration.

Run from backend/: py scripts/diagnose_dc1_demo_v325.py
Never prints passwords, OTP values, or API keys. Makes no database changes.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from sqlalchemy import inspect
from app.database import SessionLocal, engine
from app.models import (CenterCollector, Customer, Dairy, DairyCenter,
                        DairyMembership, User, V3FarmerLogin)


def main() -> int:
    print('DairyAI V3.25 read-only demo diagnostics')
    print('Database:', engine.url.render_as_string(hide_password=True))
    columns = {x['name'] for x in inspect(engine).get_columns('farmer_master_profiles')}
    print('Term interest migration:', 'OK' if 'term_interest_rate' in columns else
          'MISSING — from backend run: py -m alembic upgrade head')
    env = os.getenv('DAIRYAI_ENV', 'production').lower()
    print('Environment:', env)
    print('Farmer demo fixed OTP:', 'ON' if all((env == 'development',
          os.getenv('OTP_DEV_ECHO') == '1', os.getenv('DAIRYAI_DEMO_FIXED_OTP_ENABLED') == '1')) else 'OFF')
    print('OTP hash secret configured:', len(os.getenv('OTP_HASH_PEPPER', '')) >= 32)
    print('JWT signing secret configured:', len(os.getenv('JWT_SECRET_KEY', '')) >= 32)
    with SessionLocal() as db:
        dairy = db.query(Dairy).filter_by(dairy_code='DC1', active=True).first()
        if dairy is None:
            print('DC1 not found or inactive in the connected database')
            return 2
        centers = db.query(DairyCenter).filter_by(dairy_id=dairy.id, active=True).all()
        print('Active centers:', ', '.join(x.code for x in centers) or 'NONE')
        for code, phone in (('DEMO-NIKHIL','8805926634'), ('DEMO-02','7020444988')):
            farmer = db.query(Customer).filter_by(dairy_id=dairy.id,code=code,active=True).first()
            if farmer is None:
                print(f'{code}: MISSING farmer record; re-run the existing DC1 demo seed')
                continue
            duplicates=db.query(Customer).filter_by(dairy_id=dairy.id,phone=phone,active=True).count()
            link=db.query(V3FarmerLogin).filter_by(dairy_id=dairy.id,farmer_id=farmer.id).first()
            print(f'{code}: phone last4={(farmer.phone or "")[-4:]}; '
                  f'expected last4={phone[-4:]}; phone match={farmer.phone==phone}; '
                  f'phone duplicates={duplicates}; login link={bool(link)}')
        collectors=(db.query(User,CenterCollector,DairyCenter)
            .join(DairyMembership,(DairyMembership.user_id==User.id)&
                  (DairyMembership.dairy_id==dairy.id))
            .outerjoin(CenterCollector,(CenterCollector.dairy_id==dairy.id)&
                       (CenterCollector.user_id==User.id))
            .outerjoin(DairyCenter,(DairyCenter.id==CenterCollector.center_id)&
                       (DairyCenter.dairy_id==dairy.id))
            .filter(DairyMembership.role=='COLLECTOR',DairyMembership.active.is_(True),
                    User.active.is_(True)).all())
        print('Active collectors:', len(collectors))
        for user, assignment, center in collectors:
            print(f'  {user.name}: phone last4={(user.phone or "")[-4:] or "NONE"}; '
                  f'email login={bool(user.email)}; center={center.code if center else "UNASSIGNED"}')
    print('No records modified. Use the farmer screen with mobile only; use collector phone OTP')
    print('for a collector who has an assigned phone, or the legacy email/password login.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
