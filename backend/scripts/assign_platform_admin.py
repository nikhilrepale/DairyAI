"""One-time trusted local CLI: provision platform admin from an EXISTING user.

Run only from backend with DB access; this is intentionally not an HTTP endpoint.
"""
import argparse
from getpass import getpass

from app.database import SessionLocal
from app.models import User, PlatformAdministrator
from app.security import verify_password


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--email',required=True)
    args=parser.parse_args()
    db=SessionLocal()
    try:
        user=db.query(User).filter_by(email=args.email.strip().lower(),active=True).first()
        if not user:parser.error('Existing active user email not found')
        if not verify_password(getpass('Verify existing user password: '),user.password_hash):
            parser.error('Password verification failed')
        if input(f'GRANT PLATFORM ADMIN PRIVILEGES to {user.email}? type GRANT: ').strip()!='GRANT':
            parser.error('Cancelled')
        row=db.query(PlatformAdministrator).filter_by(user_id=user.id).first()
        if row is None:row=PlatformAdministrator(user_id=user.id,active=True);db.add(row)
        else:row.active=True
        db.commit();print('Platform admin granted; sign in at /platform-admin/')
    finally:db.close()


if __name__=='__main__':main()
