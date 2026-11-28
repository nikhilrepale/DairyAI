"""Isolated staff authentication regression tests; NEVER touches production database.

Run from the project root: python tests/auth_pin_api_smoke.py
Requires the installed backend dependencies. Uses temporary SQLite.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))

def run():
    with TemporaryDirectory(prefix='dairyai_pin_test_') as temp:
        os.environ['DATABASE_URL'] = 'sqlite:///' + str(Path(temp) / 'auth.sqlite')
        os.environ['JWT_SECRET_KEY'] = 'test-only-secret-not-for-deployment-123456789'
        os.environ['DAIRYAI_ENV'] = 'development'
        os.environ['PUBLIC_APP_BASE_URL'] = 'http://localhost:8000'
        from fastapi.testclient import TestClient
        from app.database import Base, engine, SessionLocal
        from app.main import app
        from app.models import (Dairy, User, DairyMembership, DairyCenter,
                                CenterCollector, PlatformAdministrator)
        from app.security import hash_password
        Base.metadata.create_all(engine)
        db = SessionLocal()
        try:
            dairy = Dairy(name='Test Dairy', dairy_code='TEST01', active=True)
            db.add(dairy)
            db.flush()
            admin = User(name='Test Admin', email='test-admin@unit.example',
                         password_hash=hash_password('strongAdmin123'), active=True)
            db.add(admin)
            db.flush()
            db.add(PlatformAdministrator(user_id=admin.id, active=True))
            owner = User(name='Test Owner', email='owner@unit.example', phone='9199999999',
                         password_hash=hash_password('previousOwner123'), active=True)
            collector = User(name='Test Collector', phone='9199999998',
                             password_hash=hash_password('previousCollector123'), active=True)
            db.add_all([owner, collector])
            db.flush()
            db.add_all([DairyMembership(dairy_id=dairy.id, user_id=owner.id, role='OWNER', active=True),
                        DairyMembership(dairy_id=dairy.id, user_id=collector.id, role='COLLECTOR', active=True)])
            center = DairyCenter(dairy_id=dairy.id, name='Test Centre', code='C1', active=True)
            db.add(center)
            db.flush()
            db.add(CenterCollector(dairy_id=dairy.id, center_id=center.id, user_id=collector.id))
            ids = {'OWNER': (owner.id, owner.phone), 'COLLECTOR': (collector.id, collector.phone)}
            db.commit()
        finally:
            db.close()
        client = TestClient(app)
        resp = client.post('/api/platform/login', json={'identifier':'test-admin@unit.example', 'password':'strongAdmin123'})
        assert resp.status_code == 200, resp.text
        headers = {'Authorization':'Bearer '+resp.json()['access_token']}
        listing = client.get('/api/platform/dairies/1/staff',headers=headers)
        assert listing.status_code == 200
        assert len(listing.json()['owners']) == 1 and len(listing.json()['collectors']) == 1
        for role, (uid, phone) in ids.items():
            invite_resp = client.post(f'/api/platform/dairies/1/staff/{uid}/invite', headers=headers)
            assert invite_resp.status_code == 200, invite_resp.text
            data = invite_resp.json()
            token = data['url'].split('#invite=')[1]
            info = client.post('/api/staff-activation/info',json={'invite':token})
            assert info.status_code == 200
            invalid_code = '11111111' if data['activation_code'] != '11111111' else '22222222'
            payload = {'invite':token,'phone':phone,'code':invalid_code,'pin':'6093','confirm_pin':'6093'}
            incorrect = client.post('/api/staff-activation/activate',json=payload)
            assert incorrect.status_code == 401, incorrect.text
            payload['code'] = data['activation_code']
            ok = client.post('/api/staff-activation/activate',json=payload)
            assert ok.status_code == 200, ok.text
            reused = client.post('/api/staff-activation/activate',json=payload)
            assert reused.status_code == 410
            def login(pin):
                if role == 'OWNER':
                    return client.post('/api/auth/login',json={'identifier':phone,'dairy_code':'TEST01','password':pin})
                return client.post('/api/auth/collector-otp/password-login',
                    json={'phone':phone,'dairy_code':'TEST01','password':pin})
            logged = login('6093')
            assert logged.status_code == 200, logged.text
            old_token = logged.json()['access_token']
            for _ in range(5):
                bad = login('2222')
                assert bad.status_code == 401, bad.text
            locked = login('2222')
            assert locked.status_code == 429, locked.text
            reset_resp = client.post(f'/api/platform/dairies/1/staff/{uid}/invite',headers=headers)
            assert reset_resp.status_code == 200
            reset_data = reset_resp.json()
            reset_token = reset_data['url'].split('#invite=')[1]
            reset = client.post('/api/staff-activation/activate', json={
                'invite':reset_token,'phone':phone,'code':reset_data['activation_code'],
                'pin':'7943','confirm_pin':'7943'})
            assert reset.status_code == 200, reset.text
            old_session = client.get('/api/auth/me' if role == 'OWNER' else '/api/v3/me',
                headers={'Authorization':'Bearer '+old_token})
            assert old_session.status_code == 401, old_session.text
            assert login('6093').status_code == 401
            assert login('7943').status_code == 200
            print(f'PASS {role}: invitation, validation, PIN login, lockout, reset, session revocation')

if __name__ == '__main__':
    run()
