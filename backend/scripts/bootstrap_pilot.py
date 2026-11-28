"""One-time secure provisioning of ONE dairy OWNER and separate PLATFORM ADMIN.

Requires existing tables (create_pilot_schema first). Refs/passwords never printed.
From /srv/backend: python -m scripts.bootstrap_pilot --dairy-code PILOT01 --dairy-name "Pilot Dairy" --owner-email owner@example.com --owner-name "Dairy Owner" --admin-email admin@example.com --admin-name "Platform Admin"
"""
import argparse
from getpass import getpass
from sqlalchemy import func
from app.database import SessionLocal
from app.models import Dairy, DairyMembership, PlatformAdministrator, User
from app.security import hash_password, validate_regular_password


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for field in ('dairy-code','dairy-name','owner-email','owner-name','admin-email','admin-name'):
        p.add_argument('--'+field,required=True)
    a=p.parse_args()
    code=a.dairy_code.strip().upper()
    if not code.isascii() or not code.replace('-', '').replace('_', '').isalnum():
        p.error('dairy-code must be simple letters/digits/hyphens/underscores')
    owner_mail=a.owner_email.strip().lower(); admin_mail=a.admin_email.strip().lower()
    if '@' not in owner_mail or '@' not in admin_mail or owner_mail==admin_mail:
        p.error('Provide two distinct valid-looking owner and admin email addresses')
    opass=getpass('Owner password (8+ characters, letters and digits): ')
    apass=getpass('Separate admin password (12+ characters): ')
    if len(apass)<12 or opass==apass:
        p.error('Admin password must be 12+ characters and different from owner password')
    try:validate_regular_password(opass)
    except ValueError as exc:p.error(str(exc))
    if opass!=getpass('Confirm owner password: ') or apass!=getpass('Confirm admin password: '):
        p.error('Password confirmation mismatch')
    with SessionLocal() as db:
        try:
            if db.query(Dairy.id).filter(func.lower(Dairy.dairy_code)==code.lower()).first():
                p.error('Dairy already exists; refusing duplicate')
            if db.query(User.id).filter(func.lower(User.email).in_([owner_mail,admin_mail])).first():
                p.error('User email exists; refusing to change an existing account')
            dairy=Dairy(name=a.dairy_name.strip(),dairy_code=code,preferred_language='mr')
            db.add(dairy);db.flush()
            owner=User(name=a.owner_name.strip(),email=owner_mail,password_hash=hash_password(opass),active=True)
            admin=User(name=a.admin_name.strip(),email=admin_mail,password_hash=hash_password(apass),active=True)
            db.add_all([owner,admin]);db.flush()
            db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER',active=True))
            db.add(PlatformAdministrator(user_id=admin.id,active=True))
            db.commit()
            print(f'Created dairy {code}, OWNER {owner_mail}, separate PLATFORM ADMIN {admin_mail}.')
        except Exception:
            db.rollback();raise

if __name__=='__main__': main()
