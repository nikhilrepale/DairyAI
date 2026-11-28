"""Create a separate PLATFORM ADMIN after a current-schema SQLite-to-PostgreSQL import.

Use ONLY after inspecting the imported dairy users. Existing accounts are not modified.
From backend/: python -m scripts.create_platform_admin --email admin@example.com --name "Platform Admin" --apply
"""
import argparse
from getpass import getpass
from sqlalchemy import func
from app.database import engine, SessionLocal
from app.models import PlatformAdministrator, User
from app.security import hash_password


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--email',required=True)
    p.add_argument('--name',required=True)
    p.add_argument('--apply',action='store_true')
    args=p.parse_args()
    if engine.url.get_backend_name() != 'postgresql':
        p.error('PostgreSQL only')
    email=args.email.strip().lower()
    name=args.name.strip()
    if not email or '@' not in email or len(name)<2:
        p.error('Valid name and email required')
    with SessionLocal() as db:
        if db.query(User.id).filter(func.lower(User.email)==email).first():
            p.error('Account already exists: no modifications are made')
        print(f'Will create separate platform administrator {email} (no dairy membership).')
        if not args.apply:
            print('DRY RUN. Pass --apply to create.');return
        password=getpass('Admin password (12+ characters): ')
        if len(password)<12 or password != getpass('Confirm admin password: '):
            p.error('Invalid or mismatched password')
        try:
            user=User(name=name,email=email,password_hash=hash_password(password),active=True)
            db.add(user);db.flush()
            db.add(PlatformAdministrator(user_id=user.id,active=True));db.commit()
        except Exception:
            db.rollback();raise
        print(f'Created separate platform admin: {email}')

if __name__ == '__main__': main()
