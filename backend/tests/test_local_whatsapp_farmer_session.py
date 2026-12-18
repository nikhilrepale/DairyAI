"""One-use local invitation, secure OTP, farmer cookie lifecycle; offline SQLite."""
import os
from urllib.parse import parse_qs, urlsplit
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DATABASE_URL','sqlite:///:memory:')
os.environ.setdefault('JWT_SECRET_KEY','farmer-test-signing-secret-'+'J'*48)
os.environ.setdefault('OTP_HASH_PEPPER','farmer-test-otp-pepper-'+'P'*48)

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base, get_db
from app.main import app
from app.models import Dairy, Customer, User, FarmerInvite, FarmerOtpChallenge
from app.routes.onboarding import invite, token_digest
from types import SimpleNamespace


@pytest.fixture
def pilot(monkeypatch):
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://192.168.0.55:8000')
    monkeypatch.setenv('LOCAL_FARMER_LINK_ACTIVATION','1')
    monkeypatch.setenv('OTP_HASH_PEPPER','farmer-test-otp-pepper-'+'P'*48)
    monkeypatch.setenv('JWT_SECRET_KEY','farmer-test-signing-secret-'+'J'*48)
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    @event.listens_for(engine,'connect')
    def foreign_key(conn,_):conn.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    Local=sessionmaker(bind=engine,autoflush=False)
    with Local() as db:
        dairy=Dairy(name='LAN Pilot Dairy',dairy_code='LAN01')
        admin=User(name='Admin',email='admin-lan@example.invalid',password_hash='unused')
        db.add_all([dairy,admin]); db.flush()
        farmer=Customer(dairy_id=dairy.id,code='100',name='Test Farmer',phone='9876543210',active=True)
        db.add(farmer);db.commit()
        ids=(dairy.id,admin.id,farmer.id)
    def override():
        with Local() as db:yield db
    app.dependency_overrides[get_db]=override
    try:
        with TestClient(app) as client:
            yield client,Local,ids
    finally:
        app.dependency_overrides.clear()
        engine.dispose()


def create_invite(Local,ids):
    dairy_id,admin_id,farmer_id=ids
    with Local() as db:
        context=SimpleNamespace(platform_admin=True,dairy=db.get(Dairy,dairy_id),user=db.get(User,admin_id))
        result=invite(farmer_id,request=None,context=context,db=db)
    raw=parse_qs(urlsplit(result['url']).query)['invite'][0]
    return raw,result


def test_local_whatsapp_claim_is_single_use_and_refresh_survives_access_token_loss(pilot):
    client,Local,ids=pilot
    raw,result=create_invite(Local,ids)
    assert result['lan_only'] is True and result['local_link_activation'] is True
    preview=client.get('/api/v3/onboarding/invite/preview',params={'invite':raw}).json()
    assert preview['local_link_activation'] is True
    success=client.post('/api/v3/onboarding/invite/local-claim',json={'invite':raw})
    assert success.status_code==200, success.text
    assert success.json()['verification']=='LOCAL_LINK_ONLY'
    assert client.cookies.get('dairyai_farmer_refresh')
    assert client.post('/api/v3/onboarding/invite/local-claim',json={'invite':raw}).status_code==401
    # Simulate reopening in the same browser without any sessionStorage JWT.
    refreshed=client.post('/api/v3/onboarding/session/refresh')
    assert refreshed.status_code==200,refreshed.text
    jwt=refreshed.json()['access_token']
    me=client.get('/api/v3/me',headers={'Authorization':'Bearer '+jwt})
    assert me.status_code==200 and me.json()['role']=='FARMER'
    assert client.post('/api/v3/onboarding/session/logout').status_code==200
    assert client.post('/api/v3/onboarding/session/refresh').status_code==401


def test_local_claim_rejected_by_default_and_on_public_origin(pilot,monkeypatch):
    client,Local,ids=pilot
    raw,_=create_invite(Local,ids)
    monkeypatch.delenv('LOCAL_FARMER_LINK_ACTIVATION')
    assert client.post('/api/v3/onboarding/invite/local-claim',json={'invite':raw}).status_code==404
    monkeypatch.setenv('LOCAL_FARMER_LINK_ACTIVATION','1')
    monkeypatch.setenv('DAIRYAI_ENV','production')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','https://dairyai.example.com')
    assert client.post('/api/v3/onboarding/invite/local-claim',json={'invite':raw}).status_code==404


def test_wrong_otp_cannot_consume_invite_or_create_farmer_account(pilot,monkeypatch):
    client,Local,ids=pilot
    monkeypatch.setenv('LOCAL_FARMER_LINK_ACTIVATION','0')
    raw,_=create_invite(Local,ids)
    started=client.post('/api/v3/onboarding/otp/start',json={'phone':'9876543210','invite':raw})
    assert started.status_code==200,started.text
    data=started.json()
    wrong='000000' if data['dev_otp']!='000000' else '999999'
    fail=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':data['challenge_id'],'code':wrong})
    assert fail.status_code==401
    with Local() as db:
        assert db.query(FarmerInvite).filter_by(token_hash=token_digest(raw)).one().used_at is None
        assert db.get(FarmerOtpChallenge,data['challenge_id']).attempts==1
    ok=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':data['challenge_id'],'code':data['dev_otp']})
    assert ok.status_code==200,ok.text
    assert client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':data['challenge_id'],'code':data['dev_otp']}).status_code==401


def test_refresh_survives_lost_response_and_logout_revokes_device(pilot):
    client,Local,ids=pilot
    raw,_=create_invite(Local,ids)
    assert client.post('/api/v3/onboarding/invite/local-claim',json={'invite':raw}).status_code==200
    original=client.cookies.get('dairyai_farmer_refresh')
    for _ in range(3):
        client.cookies.clear()
        client.cookies.set('dairyai_farmer_refresh',original,domain='testserver.local',path='/api/v3/onboarding/session')
        result=client.post('/api/v3/onboarding/session/refresh')
        assert result.status_code==200,result.text
        assert client.cookies.get('dairyai_farmer_refresh')==original
        assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+result.json()['access_token']}).json()['role']=='FARMER'
    assert client.post('/api/v3/onboarding/session/logout').status_code==200
    client.cookies.set('dairyai_farmer_refresh',original,domain='testserver.local',path='/api/v3/onboarding/session')
    assert client.post('/api/v3/onboarding/session/refresh').status_code==401
