"""DC1 local demo: OTP, owner center/collector management, farmer message inbox."""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from app.database import Base, get_db
from app.main import app
from app.models import (Dairy, DairyCenter, User, DairyMembership, Customer,
                        CenterFarmer, CenterCollector, V3FarmerLogin, DairyBroadcast)
from app.security import create_access_token, hash_password
from app.routes.onboarding import fixed_demo_farmer_otp


@pytest.fixture
def environment(monkeypatch):
    monkeypatch.setenv('DAIRYAI_ENV', 'development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO', '1')
    monkeypatch.setenv('DAIRYAI_DEMO_FIXED_OTP_ENABLED', '1')
    monkeypatch.setenv('DAIRYAI_DEMO_FIXED_OTP', '123456')
    monkeypatch.setenv('OTP_HASH_PEPPER', 's' * 64)
    monkeypatch.setenv('JWT_SECRET_KEY', 'a' * 64)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy = Dairy(name='DC1 demo', dairy_code='DC1', active=True)
        other = Dairy(name='DC2 other', dairy_code='DC2', active=True)
        db.add_all([dairy, other]); db.flush()
        db.add_all([DairyCenter(dairy_id=dairy.id, name='CC1 demo', code='CC1'),
                    DairyCenter(dairy_id=other.id, name='Other center', code='CC1')]);db.flush()
        owner=User(name='Owner', email='dc1-owner@example.invalid', password_hash=hash_password('sufficient-password'))
        other_owner=User(name='Other', email='dc2-owner@example.invalid', password_hash=hash_password('sufficient-password'))
        db.add_all([owner,other_owner]);db.flush()
        db.add_all([DairyMembership(dairy_id=dairy.id, user_id=owner.id, role='OWNER'),
                    DairyMembership(dairy_id=other.id, user_id=other_owner.id, role='OWNER')]);db.flush()
        farmer_auth=[]
        for code,phone in [('DEMO-NIKHIL','8805926634'),('DEMO-02','7020444988')]:
            farmer=Customer(dairy_id=dairy.id, code=code, name=code, phone=phone, active=True)
            user=User(name=code, phone=phone, account_kind='FARMER', password_hash=hash_password('sufficient-password'))
            db.add_all([farmer,user]); db.flush()
            db.add_all([DairyMembership(dairy_id=dairy.id, user_id=user.id, role='FARMER'),
                        V3FarmerLogin(dairy_id=dairy.id, farmer_id=farmer.id, user_id=user.id),
                        CenterFarmer(dairy_id=dairy.id, center_id=1, farmer_id=farmer.id)])
            farmer_auth.append((farmer.id, user.id, phone))
        db.commit()
        app.dependency_overrides[get_db]=lambda: db
        try:
            with TestClient(app) as client:
                yield client, db, dairy, other, owner, other_owner, farmer_auth
        finally:
            app.dependency_overrides.clear()
    engine.dispose()


def token(user, dairy):
    return {'Authorization': 'Bearer '+create_access_token(user.id,dairy.id)}


def test_fixed_otp_only_exact_demo_identities(environment, monkeypatch):
    client, db, dairy, other, owner, _, farmer_auth=environment
    for _, _, phone in farmer_auth:
        resp=client.post('/api/v3/onboarding/otp/start',json={'phone':phone,'dairy_code':'DC1'})
        assert resp.status_code==200, resp.text
        obj=resp.json()
        assert obj['dev_otp']=='123456'
        login=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':obj['challenge_id'],'code':'123456'})
        assert login.status_code==200, login.text
        assert login.json()['role']=='FARMER'
    assert fixed_demo_farmer_otp(db,dairy.id,farmer_auth[0][0],farmer_auth[0][2])=='123456'
    monkeypatch.setenv('DAIRYAI_ENV','production')
    assert fixed_demo_farmer_otp(db,dairy.id,farmer_auth[0][0],farmer_auth[0][2]) is None
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.delenv('DAIRYAI_DEMO_FIXED_OTP_ENABLED')
    assert fixed_demo_farmer_otp(db,dairy.id,farmer_auth[0][0],farmer_auth[0][2]) is None
    assert fixed_demo_farmer_otp(db,other.id,farmer_auth[0][0],farmer_auth[0][2]) is None


def test_owner_can_create_center_and_collector_and_reassign(environment):
    client,db,dairy,other,owner,other_owner,farmer_auth=environment
    mine=token(owner,dairy)
    created=client.post('/api/v3/centers',headers=mine,json={'code':'CC2','name':'Owner Center 2'})
    assert created.status_code==201,created.text
    center_id=created.json()['id']
    user=client.post('/api/v3/owner/collectors',headers=mine,
        json={'name':'Demo Collector','phone':'9123456789','center_id':center_id})
    assert user.status_code==201,user.text
    collector_id=user.json()['user_id']
    assert user.json()['login_method']=='INVITATION_PIN'
    assert db.query(CenterCollector).filter_by(dairy_id=dairy.id,user_id=collector_id,center_id=center_id).count()==1
    assert len(client.get('/api/v3/owner/collectors',headers=mine).json()['collectors'])==1
    moved=client.post('/api/v3/owner/collectors',headers=mine,
        json={'name':'Demo Collector','phone':'9123456789','center_id':1})
    assert moved.status_code==201,moved.text
    assert moved.json()['created'] is False
    assert db.query(CenterCollector).filter_by(dairy_id=dairy.id,user_id=collector_id,center_id=1).count()==1
    no=client.get('/api/v3/owner/collectors',headers=token(other_owner,other))
    assert no.status_code==200 and no.json()['collectors']==[]
    bad=client.post('/api/v3/owner/collectors',headers=mine,json={'name':'Bad takeover','phone':farmer_auth[0][2],'center_id':1})
    assert bad.status_code==201,bad.text  # separate same-phone role accounts
    assert db.query(V3FarmerLogin).filter_by(user_id=bad.json()['user_id']).count()==0
    deny=client.post('/api/v3/owner/collectors',headers=token(other_owner,other),
        json={'name':'Cross-dairy','phone':'9222222222','center_id':center_id})
    assert deny.status_code==404


def test_owner_message_is_visible_to_target_farmers_not_other_dairy(environment):
    client,db,dairy,other,owner,_,farmers=environment
    sent=client.post('/api/v3/messages/send',headers=token(owner,dairy),json={
        'message':'उद्या दूध संकलन सकाळी ७ वाजता','center_id':1})
    assert sent.status_code==201,sent.text
    assert sent.json()['recipients']==2
    assert db.query(DairyBroadcast).filter_by(dairy_id=dairy.id).count()==1
    for _, uid, _ in farmers:
        # Generate a real farmer token and read their scoped inbox.
        farmer_user=db.get(User,uid)
        resp=client.get('/api/v3/messages/mine',headers=token(farmer_user,dairy))
        assert resp.status_code==200,resp.text
        assert resp.json()['messages'][0]['message']=='उद्या दूध संकलन सकाळी ७ वाजता'
    denied=client.get('/api/v3/messages/mine',headers=token(owner,dairy))
    assert denied.status_code==403
