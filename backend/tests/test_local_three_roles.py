"""Offline integration tests for real FastAPI role APIs (not live SMS or Postgres)."""
import os
os.environ.setdefault('DATABASE_URL','sqlite:///:memory:')
os.environ['DAIRYAI_ENV']='development'
os.environ['JWT_SECRET_KEY']='local-regression-jwt-secret-' + 'X'*48
os.environ['OTP_HASH_PEPPER']='local-regression-otp-secret-' + 'Q'*48
os.environ['OTP_DEV_ECHO']='1'

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.main import app
from app.models import Dairy, User, PlatformAdministrator, DairyMembership
from app.security import hash_password
from scripts.local_three_role_smoke import flow


def test_admin_owner_collector_transaction_and_idempotency(monkeypatch):
    monkeypatch.setenv("DAIRYAI_ENV","development")
    monkeypatch.setenv("PUBLIC_APP_BASE_URL","http://localhost:8000")
    engine = create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    @event.listens_for(engine,'connect')
    def fk_on(conn, _):
        conn.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    Local = sessionmaker(bind=engine,autoflush=False)
    with Local() as db:
        dairy = Dairy(name='Integration Dairy', dairy_code='PILOT01',preferred_language='mr')
        owner = User(name='Owner',email='owner@example.invalid',password_hash=hash_password('local-owner-123456'))
        admin = User(name='Admin',email='admin@example.invalid',password_hash=hash_password('local-admin-123456'))
        db.add_all([dairy,owner,admin]);db.flush()
        db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER',active=True))
        db.add(PlatformAdministrator(user_id=admin.id,active=True))
        db.commit()
    def override():
        with Local() as db:
            yield db
    app.dependency_overrides[get_db] = override
    try:
        with TestClient(app) as client:
            def send(method,path,data=None,token=None):
                r=client.request(method,path,json=data,
                    headers={'Authorization':'Bearer '+token} if token else None)
                assert r.status_code < 400,(method,path,r.status_code,r.text)
                return r.json()
            result=flow(send,admin_email='admin@example.invalid',admin_password='local-admin-123456',
                         owner_email='owner@example.invalid',owner_password='local-owner-123456')
            assert result['collection_id'] > 0
            owner_token=send('POST','/api/auth/login',{'identifier':'owner@example.invalid','password':'local-owner-123456'})['access_token']
            admin_token=send('POST','/api/platform/login',{'identifier':'admin@example.invalid','password':'local-admin-123456'})['access_token']
            # Admin cannot use dairy-scoped owner APIs without membership.
            assert client.get('/api/v3/centers',headers={'Authorization':'Bearer '+admin_token}).status_code == 401
            # An owner JWT cannot access platform-wide revenue or dairies.
            assert client.get('/api/platform/dairies',headers={'Authorization':'Bearer '+owner_token}).status_code == 401
            # All screens are real static pages served from this same app.
            for route in ('/', '/platform-admin/', '/ecosystem/owner.html', '/ecosystem/collector.html'):
                assert client.get(route).status_code == 200,route
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
