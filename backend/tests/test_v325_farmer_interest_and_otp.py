"""V3.25 real FastAPI HTTP regressions for farmer management + OTP."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (Customer, Dairy, DairyCenter, DairyMembership, FarmerMasterProfile,
                        Advance, User, CenterFarmer, CollectorOtpChallenge, V3FarmerLogin)
from app.security import create_access_token, hash_password
from app.services.settlements import SettlementService


@pytest.fixture
def demo(monkeypatch):
    monkeypatch.setenv('DAIRYAI_ENV', 'development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO', '1')
    monkeypatch.setenv('DAIRYAI_DEMO_FIXED_OTP_ENABLED', '1')
    monkeypatch.setenv('DAIRYAI_DEMO_FIXED_OTP', '123456')
    monkeypatch.setenv('OTP_HASH_PEPPER', 'p' * 64)
    monkeypatch.setenv('JWT_SECRET_KEY', 'j' * 64)
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy = Dairy(name='My Dairy', dairy_code='DC1', active=True)
        second = Dairy(name='Other Dairy', dairy_code='DC2', active=True)
        db.add_all([dairy, second]); db.flush()
        center = DairyCenter(dairy_id=dairy.id, name='CC1 Center', code='CC1', active=True)
        db.add(center); db.flush()
        owner = User(name='Owner', email='owner325@example.invalid', password_hash=hash_password('secret-password-123456'))
        db.add(owner); db.flush()
        db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER',active=True))
        db.commit()
        auth = {'Authorization': 'Bearer '+create_access_token(owner.id,dairy.id)}
        app.dependency_overrides[get_db] = lambda: db
        try:
            with TestClient(app) as client:
                yield client, db, dairy, center, auth
        finally:
            app.dependency_overrides.clear()
    engine.dispose()


def add_farmer(client, center, auth, code, phone, **kwargs):
    data = {'code':code, 'name':f'Farmer {code}', 'phone':phone, 'center_id':center.id,
            'milk_category':'COW1','bachat_per_litre':'1.00'}
    data.update(kwargs)
    return client.post('/api/v3/owner/farmers',json=data,headers=auth)


def test_owner_farmer_creation_without_missing_fields(demo):
    client, db, dairy, center, auth = demo
    r = add_farmer(client,center,auth,'151','9011111151')
    assert r.status_code == 201, r.text
    profile = client.get('/api/v3/farmer-profiles/'+str(r.json()['id']),headers=auth)
    assert profile.status_code == 200, profile.text
    assert profile.json()['term_interest_rate'] is None
    assert profile.json()['annual_interest_rate'] is None
    assert profile.json()['financial_effective_from'] is None
    assert profile.json()['version'] == 1


def test_term_advance_defaults_and_explicit_override(demo):
    client, db, dairy, center, auth = demo
    r = add_farmer(client,center,auth,'152','9011111152',term_interest_rate='2.50',
                   annual_interest_rate='12.00',financial_effective_from='2026-11-11')
    assert r.status_code == 201, r.text
    fid = r.json()['id']
    p = client.get(f'/api/v3/farmer-profiles/{fid}',headers=auth).json()
    assert p['term_interest_rate']=='2.5000' and p['annual_interest_rate']=='12.0000'
    payload = {'customer_id':fid,'principal':'1000.00','installment':'100.00',
               'advance_date':'2026-11-11','note':'ten-day demo'}
    response=client.post('/api/v2/advances',json=payload,headers=auth)
    assert response.status_code == 201,response.text
    assert response.json()['rate_source'] == 'FARMER_TERM_DEFAULT'
    assert response.json()['term_interest_rate'] == '2.5000'
    preview = SettlementService(db,dairy.id).customer_preview(db.get(Customer,fid),date(2026,11,11),date(2026,11,20))
    # No milk earned yet; interest is due, not recovered or lost.
    assert preview['advance_interest'] == '0.00', preview
    assert preview['recovery']['categories']['advance_interest']['new_due'] == '25.00'
    assert preview['recovery']['categories']['advance_interest']['outstanding'] == '25.00'
    # An explicit advance rate takes priority and is snapshotted independently.
    other=client.post('/api/v2/advances',headers=auth,json={**payload,'term_interest_rate':'1.0','advance_date':'2026-11-12'})
    assert other.status_code == 201,other.text
    assert other.json()['rate_source'] == 'ADVANCE' and other.json()['term_interest_rate'] == '1.0'
    # A profile update changes only new advances, not already-issued ones.
    changed=client.put(f'/api/v3/owner/farmers/{fid}/complete',headers=auth,json={
        'expected_version':1,'name':'Farmer 152','phone':'9011111152','center_id':center.id,
        'milk_category':'COW1','bachat_per_litre':'1','term_interest_rate':'3.0'
    })
    assert changed.status_code == 200, changed.text
    assert db.get(Advance,response.json()['id']).term_interest_rate == Decimal('2.5000')
    assert db.get(FarmerMasterProfile,db.query(FarmerMasterProfile).filter_by(farmer_id=fid).first().id).annual_interest_rate == Decimal('12.0')


def test_legacy_annual_is_not_per_term(demo):
    client,db,dairy,center,auth=demo
    r=add_farmer(client,center,auth,'153','9011111153',annual_interest_rate='12.00')
    assert r.status_code==201,r.text
    adv=client.post('/api/v2/advances',headers=auth,json={
        'customer_id':r.json()['id'],'principal':'1000','installment':'100',
        'advance_date':'2026-11-11','note':'annual fallback'})
    assert adv.status_code==201,adv.text
    assert adv.json()['term_interest_rate'] is None
    assert adv.json()['rate_source']=='DAIRY_ANNUAL_POLICY'


def test_farmer_demo_otp_without_prior_binding_and_replay(demo):
    client,db,dairy,center,auth=demo
    for code,phone in [('DEMO-NIKHIL','8805926634'),('DEMO-02','7020444988')]:
        created=add_farmer(client,center,auth,code,phone)
        assert created.status_code==201,created.text
        response=client.post('/api/v3/onboarding/otp/start',json={'phone':phone})  # actual farmer UI leaves dairy code blank
        assert response.status_code==200,response.text
        assert response.json().get('dev_otp')=='123456',response.text
        challenge=response.json()['challenge_id']
        wrong=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':challenge,'code':'111111'})
        assert wrong.status_code==401
        login=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':challenge,'code':'123456'})
        assert login.status_code==200,login.text
        assert login.json()['role']=='FARMER'
        assert db.query(V3FarmerLogin).filter_by(dairy_id=dairy.id,farmer_id=created.json()['id']).count()==1
        assert client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':challenge,'code':'123456'}).status_code==401


def test_unregistered_or_production_phone_does_not_get_fixed_code(demo,monkeypatch):
    client,db,dairy,center,auth=demo
    unknown=client.post('/api/v3/onboarding/otp/start',json={'phone':'9777777777','dairy_code':'DC1'})
    assert unknown.status_code==200 and 'dev_otp' not in unknown.json()
    add_farmer(client,center,auth,'DEMO-NIKHIL','8805926634')
    monkeypatch.setenv('DAIRYAI_ENV','production')
    response=client.post('/api/v3/onboarding/otp/start',json={'phone':'8805926634','dairy_code':'DC1'})
    assert response.status_code==200 and 'dev_otp' not in response.json()
    assert client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':response.json()['challenge_id'],'code':'123456'}).status_code==401


def test_collector_owner_provisioning_invitation_pin(demo,monkeypatch):
    from urllib.parse import parse_qs, urlsplit
    monkeypatch.setenv('COLLECTOR_OTP_ENABLED','0')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://localhost:8000')
    client,db,dairy,center,auth=demo
    created=client.post('/api/v3/owner/collectors',headers=auth,json={
        'name':'Collector One','phone':'9123456789','center_id':center.id})
    assert created.status_code==201,created.text
    assert created.json()['login_method']=='INVITATION_PIN'
    assert client.post('/api/auth/collector-otp/start',json={'phone':'9123456789','dairy_code':'DC1'}).status_code==404
    invite=client.post(f"/api/v3/owner/collectors/{created.json()['user_id']}/invite",headers=auth)
    assert invite.status_code==200,invite.text
    secret=parse_qs(urlsplit(invite.json()['url']).fragment)['invite'][0]
    activated=client.post('/api/staff-activation/activate',json={'invite':secret,'pin':'6194','confirm_pin':'6194'})
    assert activated.status_code==200,activated.text
    verified=client.post('/api/auth/collector-otp/password-login',json={'phone':'9123456789','dairy_code':'DC1','password':'6194'})
    assert verified.status_code==200,verified.text
    assert verified.json()['role']=='COLLECTOR'
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+verified.json()['access_token']}).status_code==200
    assert client.post('/api/staff-activation/activate',json={'invite':secret,'pin':'6194','confirm_pin':'6194'}).status_code==410


def test_collector_timezone_aware_expiry(demo,monkeypatch):
    monkeypatch.setenv('COLLECTOR_OTP_ENABLED','1')
    client,db,dairy,center,auth=demo
    client.post('/api/v3/owner/collectors',headers=auth,json={'name':'Collector T','phone':'9123456789','center_id':center.id})
    response=client.post('/api/auth/collector-otp/start',json={'phone':'9123456789','dairy_code':'DC1'})
    assert response.status_code==200,response.text
    challenge=db.get(CollectorOtpChallenge,response.json()['challenge_id'])
    challenge.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
    db.flush()
    assert client.post('/api/auth/collector-otp/verify',json={'challenge_id':challenge.id,'code':response.json()['dev_otp']}).status_code==401


def test_unlinked_fixed_demo_phone_is_not_ambiguous(demo):
    client,db,dairy,center,auth=demo
    assert add_farmer(client,center,auth,'DEMO-NIKHIL','8805926634').status_code==201
    # Current owner API blocks duplicates before they create ambiguity.
    assert add_farmer(client,center,auth,'REGULAR-02','8805926634').status_code==409
    # A preexisting imported duplicate can still exist; OTP must not guess.
    db.add(Customer(dairy_id=dairy.id,code='REGULAR-02',name='Historical duplicate',
                    phone='8805926634',active=True))
    db.commit()
    res=client.post('/api/v3/onboarding/otp/start',json={'phone':'8805926634'})
    assert res.status_code==200 and 'dev_otp' not in res.json()


def test_unlinked_fixed_demo_staff_phone_cannot_be_taken_over(demo):
    client,db,dairy,center,auth=demo
    add_farmer(client,center,auth,'DEMO-NIKHIL','8805926634')
    staff=User(name='Staff',account_kind='COLLECTOR',phone='8805926634',password_hash=hash_password('staff-secret-pass'))
    db.add(staff);db.flush()
    db.add(DairyMembership(dairy_id=dairy.id,user_id=staff.id,role='COLLECTOR',active=True));db.commit()
    res=client.post('/api/v3/onboarding/otp/start',json={'phone':'8805926634','dairy_code':'DC1'})
    # Same number can belong to distinct role accounts, but may never take over staff.
    assert res.status_code==200,res.text
    login=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':res.json()['challenge_id'],'code':res.json()['dev_otp']})
    assert login.status_code==200,login.text
    assert db.get(User,staff.id).account_kind=='COLLECTOR'
    assert db.query(DairyMembership).filter_by(user_id=staff.id,role='COLLECTOR').one().active
    assert db.query(V3FarmerLogin).filter_by(user_id=staff.id).count()==0
