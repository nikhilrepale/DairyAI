"""Role-specific password / no-SMS WhatsApp invitation integration tests."""
import os
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DATABASE_URL','sqlite:///:memory:')
os.environ.setdefault('JWT_SECRET_KEY','testing-signing-key-'+'A'*55)
os.environ.setdefault('OTP_HASH_PEPPER','testing-otp-pepper-'+'P'*60)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine,event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base,get_db
from app.main import app
from app.models import (Customer,Dairy,DairyCenter,DairyMembership,PlatformAdministrator,
                        User,FarmerInvite)
from app.routes.onboarding import invite
from app.security import hash_password,validate_regular_password
from app.schemas import RegisterDairyIn
from types import SimpleNamespace


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','https://my-temporary.trycloudflare.com')
    monkeypatch.setenv('FARMER_MAGIC_LINK_ENABLED','1')
    monkeypatch.setenv('COLLECTOR_OTP_ENABLED','0')
    monkeypatch.setenv('OTP_DEV_ECHO','0')
    monkeypatch.setenv('JWT_SECRET_KEY','test-signing-key-'+'N'*60)
    monkeypatch.setenv('OTP_HASH_PEPPER','test-otp-pepper-'+'R'*60)
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    @event.listens_for(engine,'connect')
    def fk(dbapi,_): dbapi.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    Session=sessionmaker(bind=engine,autoflush=False)
    with Session() as db:
        d=Dairy(name='A Dairy',dairy_code='AAAA1')
        d2=Dairy(name='Other Dairy',dairy_code='BBBB2')
        owner=User(name='Owner',email='owner@sample.invalid',password_hash=hash_password('Owner2026'))
        other=User(name='Other',email='other@sample.invalid',password_hash=hash_password('Other2026'))
        admin=User(name='Admin',email='admin@sample.invalid',password_hash=hash_password('LongAdminPassword123'))
        db.add_all([d,d2,owner,other,admin]);db.flush()
        db.add_all([DairyMembership(dairy_id=d.id,user_id=owner.id,role='OWNER'),
                    DairyMembership(dairy_id=d2.id,user_id=other.id,role='OWNER'),
                    PlatformAdministrator(user_id=admin.id)])
        center=DairyCenter(dairy_id=d.id,name='Main Center',code='MAIN')
        farmer=Customer(dairy_id=d.id,code='101',name='Test Farmer',phone='9876543210',active=True)
        db.add_all([center,farmer]);db.commit()
        ids={'dairy':d.id,'farmer':farmer.id,'owner':owner.id,'admin':admin.id,'center':center.id}
    def override():
        with Session() as db: yield db
    app.dependency_overrides[get_db]=override
    try:
        with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as client:
            yield client,Session,ids
    finally:
        app.dependency_overrides.clear();engine.dispose()


def api_token(client,user,pw,dairy=None):
    payload={'identifier':user,'password':pw}
    if dairy:payload['dairy_code']=dairy
    r=client.post('/api/auth/login',json=payload)
    assert r.status_code==200,r.text
    return r.json()['access_token']


def test_farmer_one_click_invitation_no_otp_and_persistent_session(pilot,monkeypatch):
    c,Session,ids=pilot
    with Session() as db:
        context=SimpleNamespace(platform_admin=True,dairy=db.get(Dairy,ids['dairy']),user=db.get(User,ids['admin']))
        response=invite(ids['farmer'],None,context,db)
    token=parse_qs(urlsplit(response['url']).query)['invite'][0]
    assert response['magic_link_activation'] is True
    before=c.get('/api/v3/onboarding/invite/preview',params={'invite':token})
    assert before.status_code==200 and before.headers['cache-control']=='no-store'
    with Session() as db:
        assert db.query(FarmerInvite).first().used_at is None  # GET never activates
    activated=c.post('/api/v3/onboarding/invite/activate',json={'invite':token})
    assert activated.status_code==200,activated.text
    assert activated.json()['verification']=='INVITE_LINK'
    assert 'secure' in activated.headers.get('set-cookie','').lower()
    assert c.post('/api/v3/onboarding/invite/activate',json={'invite':token}).status_code==401
    assert c.post('/api/v3/onboarding/session/refresh').status_code==200
    assert c.post('/api/v3/onboarding/session/logout').status_code==200
    assert c.post('/api/v3/onboarding/session/refresh').status_code==401
    monkeypatch.setenv('FARMER_MAGIC_LINK_ENABLED','0')
    assert c.post('/api/v3/onboarding/invite/activate',json={'invite':'A'*32}).status_code==404


def test_collector_password_owner_and_admin_workflows(pilot):
    c,Session,ids=pilot
    owner=api_token(c,'owner@sample.invalid','Owner2026')
    other=api_token(c,'other@sample.invalid','Other2026')
    admin=c.post('/api/platform/login',json={'identifier':'admin@sample.invalid','password':'LongAdminPassword123'}).json()['access_token']
    headers={'Authorization':'Bearer '+owner}
    r=c.post('/api/v3/owner/collectors',json={'name':'Milk Collector','phone':'9567890123',
        'center_id':ids['center'],'password':'Milk2026'},headers=headers)
    assert r.status_code==201,r.text
    uid=r.json()['user_id']
    url='/api/auth/collector-otp/password-login'
    def login(pw,code='AAAA1'):
        return c.post(url,json={'phone':'9567890123','dairy_code':code,'password':pw})
    assert login('wrongwrong').status_code==401
    assert login('Milk2026','BBBB2').status_code==401
    # The owner-supplied password is ignored; the invitee sets their own PIN.
    assert login('Milk2026').status_code==401
    invite_path=f'/api/v3/owner/collectors/{uid}/invite'
    assert c.post(invite_path,headers={'Authorization':'Bearer '+other}).status_code==404
    invite=c.post(invite_path,headers=headers)
    assert invite.status_code==200,invite.text
    secret=parse_qs(urlsplit(invite.json()['url']).fragment)['invite'][0]
    activate='/api/staff-activation/activate'
    assert c.post(activate,json={'invite':secret,'pin':'6194','confirm_pin':'7295'}).status_code==422
    assert c.post(activate,json={'invite':secret,'pin':'6194','confirm_pin':'6194'}).status_code==200
    assert c.post(activate,json={'invite':secret,'pin':'7295','confirm_pin':'7295'}).status_code==410
    good=login('6194')
    assert good.status_code==200,good.text
    me=c.get('/api/v3/me',headers={'Authorization':'Bearer '+good.json()['access_token']})
    assert me.json()['role']=='COLLECTOR'
    assert c.post('/api/auth/collector-otp/start',json={'phone':'9567890123','dairy_code':'AAAA1'}).status_code==404
    assert c.put(f'/api/v3/owner/collectors/{uid}/password',json={'password':'Updated123'},
                headers={'Authorization':'Bearer '+other}).status_code==404
    assert c.put(f'/api/v3/owner/collectors/{uid}/password',json={'password':'Updated123'},
                headers=headers).status_code==200
    assert c.get('/api/v3/me',headers={'Authorization':'Bearer '+good.json()['access_token']}).status_code==401
    assert login('6194').status_code==401
    assert login('Updated123').status_code==200
    own=c.post('/api/auth/collector-otp/change-password',json={
        'current_password':'Updated123','new_password':'7295'},
        headers={'Authorization':'Bearer '+login('Updated123').json()['access_token']})
    assert own.status_code==200,own.text
    assert c.get('/api/v3/me',headers={'Authorization':'Bearer '+own.json()['access_token']}).status_code==200
    assert login('Updated123').status_code==401
    assert login('7295').status_code==200
    assert c.put(f'/api/platform/dairies/{ids["dairy"]}/setup/collectors/{uid}/password',
        json={'password':'AdminNew88'},headers={'Authorization':'Bearer '+admin}).status_code==200
    assert login('AdminNew88').status_code==200


def test_public_tunnel_disables_anonymous_dairy_registration(pilot):
    client,_,_=pilot
    attempt=client.post('/api/auth/register',json={
        'dairy_name':'Uninvited Dairy','dairy_code':'UNINVITED',
        'name':'Uninvited User','email':'outsider@invalid.test',
        'password':'Milk2026'})
    assert attempt.status_code==403


def test_password_policy_owner_not_twelve_but_not_weak():
    assert validate_regular_password('Sarika25')=='Sarika25'
    for password in ('abc123','12345678','password123','abcdefghi'):
        with pytest.raises(ValueError):validate_regular_password(password)
    data=RegisterDairyIn(dairy_name='Test Dairy',dairy_code='TEST01',name='Owner Name',
        email='owner@dummy.invalid',password='Sarika25')
    assert data.password=='Sarika25'
    with pytest.raises(Exception):RegisterDairyIn(dairy_name='Test Dairy',dairy_code='TEST01',
        name='Owner Name',email='owner@dummy.invalid',password='abcdefghi')


def test_sms_otp_remains_disabled_by_default(pilot, monkeypatch):
    c, _, _ = pilot
    monkeypatch.delenv('FARMER_SMS_OTP_ENABLED', raising=False)
    monkeypatch.delenv('COLLECTOR_OTP_ENABLED', raising=False)
    assert c.post('/api/v3/onboarding/otp/start', json={'phone':'9876543210'}).status_code == 410
    assert c.post('/api/auth/collector-otp/start', json={'phone':'9567890123','dairy_code':'AAAA1'}).status_code == 404
