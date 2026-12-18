"""V3.20 demo setup: tenant scope, repeatability, seeded data and real auth endpoints."""
import pytest
from datetime import date
from decimal import Decimal
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    CenterCollector, CenterFarmer, Customer, Dairy, DairyCenter, DairyMembership,
    User, V3MilkCollection, V3Notification, V3OutboxEvent, DairyBroadcast,
)
from app.security import hash_password, verify_password
from scripts.setup_dc1_cc1_demo import locate, report, setup, COLLECTOR_EMAIL


@pytest.fixture
def db():
    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        d = Dairy(name='Demo Dairy', dairy_code='DC1')
        other = Dairy(name='Other Dairy', dairy_code='DC2')
        session.add_all([d, other]); session.flush()
        session.add_all([DairyCenter(dairy_id=d.id, code='CC1', name='Demo Center'),
                         DairyCenter(dairy_id=other.id, code='CC1', name='Other Center')])
        owner = User(name='Demo Owner', email='owner@example.invalid', password_hash=hash_password('ownerpass123456'))
        session.add(owner); session.flush()
        session.add(DairyMembership(dairy_id=d.id, user_id=owner.id, role='OWNER'))
        existing = Customer(dairy_id=d.id, code='5', name='Verified existing farmer', active=True)
        session.add(existing); session.flush()
        session.add(CenterFarmer(dairy_id=d.id, farmer_id=existing.id, center_id=1))
        session.commit()
        yield session
    engine.dispose()


def test_dry_run_does_not_change_data(db):
    result = setup(db, apply=False)
    assert result['mode'] == 'dry_run'
    assert db.query(Customer).filter_by(dairy_id=1).count() == 1
    assert db.query(V3MilkCollection).count() == 0


def test_dev_only_and_other_tenant_is_untouched(db):
    with pytest.raises(ValueError, match='development'):
        setup(db, apply=True, environment='production')
    assert db.query(Customer).filter_by(dairy_id=2).count() == 0


def test_creates_accounts_and_activity_idempotently(db):
    day = date(2026, 11, 14)
    results = setup(db, apply=True, demo_day=day, environment='development', password='collector-strong-secret')
    assert results['created'] == 56  # roll 5 existed
    assert results['demo_logins_created'] == 2
    assert results['collector_created'] is True
    assert results['sample_milk_created'] >= 110
    assert results['welcome_message_created'] is True
    assert db.query(Customer).filter_by(dairy_id=1).count() == 57
    assert db.query(Customer).filter_by(dairy_id=2).count() == 0
    assert db.query(V3Notification).count() >= db.query(V3MilkCollection).count()
    assert db.query(V3Notification).filter_by(kind="OWNER_MESSAGE").count() > 0
    assert db.query(V3OutboxEvent).count() == db.query(V3Notification).count()
    assert db.query(DairyBroadcast).count() == 1
    assert db.query(Customer).filter_by(dairy_id=1, code='5').one().name == 'Verified existing farmer'
    collector = db.query(User).filter_by(email=COLLECTOR_EMAIL).one()
    assert verify_password('collector-strong-secret',collector.password_hash)
    assert db.query(CenterCollector).filter_by(dairy_id=1, user_id=collector.id, center_id=1).count()==1
    second = setup(db, apply=True, demo_day=day, environment='development', password='collector-strong-secret')
    assert second['created'] == second['demo_logins_created'] == second['sample_milk_created'] == 0
    assert second['welcome_message_created'] is False
    assert db.query(DairyBroadcast).count() == 1
    assert len(report(db, *locate(db))) == 57


def test_existing_real_milk_is_not_changed(db):
    owner=db.query(User).filter_by(email='owner@example.invalid').one()
    db.add(V3MilkCollection(dairy_id=1, center_id=1, farmer_id=1, collector_id=owner.id,
                            collection_date=date(2026,11,14), shift='morning', milk_type='cow',
                            quantity_litres=Decimal('19.500'), client_request_id='real-existing-id',
                            state='RECEIVED', delivery_state='CHECK'))
    db.commit()
    result=setup(db,apply=True,demo_day=date(2026,11,14),environment='development',password='strong-collector-pass')
    assert result['sample_milk_created'] > 0
    existing=db.query(V3MilkCollection).filter_by(client_request_id='real-existing-id').one()
    assert existing.quantity_litres==Decimal('19.500')


def test_farmer_and_collector_auth_api(db, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('OTP_HASH_PEPPER','z'*64)
    monkeypatch.setenv('JWT_SECRET_KEY','q'*64)
    setup(db,apply=True,demo_day=date.today(),environment='development',password='collector-strong-secret')
    app.dependency_overrides[get_db]=lambda: db
    try:
        client=TestClient(app)
        for phone in ('8805926634','7020444988'):
            started=client.post('/api/v3/onboarding/otp/start',json={'dairy_code':'DC1','phone':phone})
            assert started.status_code==200,started.text
            issued=started.json()
            login=client.post('/api/v3/onboarding/otp/verify',json={
                'challenge_id':issued['challenge_id'],'code':issued['dev_otp']})
            assert login.status_code==200,login.text
            token=login.json()['access_token']
            headers={'Authorization':'Bearer '+token}
            assert client.get('/api/v3/me',headers=headers).json()['role']=='FARMER'
            assert client.get('/api/v3/notifications',headers=headers).json()['notifications']
            assert client.get('/api/v3/messages/mine',headers=headers).json()['messages']
        collector=client.post('/api/auth/login',json={
            'identifier':COLLECTOR_EMAIL,'password':'collector-strong-secret','dairy_code':'DC1'})
        assert collector.status_code==200,collector.text
        token=collector.json()['access_token']
        headers={'Authorization':'Bearer '+token}
        assert client.get('/api/v3/me',headers=headers).json()['role']=='COLLECTOR'
        assert client.get('/api/v3/centers',headers=headers).json()['centers'][0]['code']=='CC1'
    finally:
        app.dependency_overrides.clear()
