"""Regression coverage for invitation-only, passwordless farmer access."""
from datetime import timedelta
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import jwt
import pytest
from fastapi import Response
from fastapi.testclient import TestClient
from app.main import app
from app.models import Dairy, User, FarmerInvite, StaffPinState, DeviceAuthSession, FarmerRefreshSession
from app.routes import onboarding
from app.security import hash_password
from app.services import device_sessions as ds
from test_whatsapp_magic_and_collector_password import pilot

BASE = '/api/auth/install/farmer'
REFRESH = '/api/v3/onboarding/session/refresh'
MIGRATE = '/api/auth/device-session/farmer/passwordless'

def make_invite(Session, ids):
    with Session() as db:
        ctx = SimpleNamespace(platform_admin=True,dairy=db.get(Dairy,ids['dairy']),user=db.get(User,ids['admin']))
        item = onboarding.invite(ids['farmer'],None,ctx,db)
    return parse_qs(urlsplit(item['url']).query)['invite'][0]

def assert_farmer(client, result):
    assert result.status_code == 200, result.text
    data = result.json()
    claims = jwt.decode(data['access_token'], options={'verify_signature':False})
    assert data['role']=='FARMER' and claims['exp']-claims['iat']==600 and not claims.get('sid')
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+data['access_token']}).status_code==200

@pytest.mark.parametrize('isolated',[False,True])
def test_install_claim_without_pin_or_numeric_code(pilot, isolated):
    c, Session, ids = pilot
    invite = make_invite(Session,ids)
    assert c.get('/farmer/activate',params={'invite':invite}).status_code==200
    prep = c.post(BASE+'/prepare',json={'invite':invite})
    assert prep.status_code==200, prep.text
    assert 'code' not in prep.json()
    with Session() as db:
        assert db.query(FarmerInvite).first().used_at is None
    assert c.post(BASE+'/activate',json={'pin':'6492','confirm_pin':'6492'}).status_code==404
    assert c.post(BASE+'/enroll-pin',json={'pin':'6492','confirm_pin':'6492'}).status_code==404
    assert c.post('/api/auth/device-pin-login',json={'role':'farmer','pin':'6492'}).status_code==422
    with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as installed:
        if isolated:
            # Storage isolation: the original private invite still works, no code.
            assert installed.post(BASE+'/claim',json={}).status_code==404
            assert installed.post(BASE+'/claim',json={'code':'ABCD-EFGH-JKLM'}).status_code==404
            active = installed
            result = active.post(BASE+'/claim',json={'invite':invite})
        else:
            active = c
            result = active.post(BASE+'/claim',json={})
        assert_farmer(active,result)
        assert active.cookies.get('dairyai_farmer_refresh')
        assert active.post(BASE+'/claim',json={'invite':invite}).status_code==410
        assert_farmer(active,active.post(REFRESH))
        assert active.post('/api/v3/onboarding/session/logout').status_code==200
        assert active.post(REFRESH).status_code==401

@pytest.mark.parametrize('invalid',[None,'expired','revoked','phone_changed','credential_changed'])
def test_upgrade_v459_farmer_cookie_without_pin(pilot,invalid):
    c, Session, ids = pilot
    with Session() as db:
        user, farmer = onboarding.create_farmer_account(db, SimpleNamespace(
            phone='9876543210',dairy_id=ids['dairy'],farmer_id=ids['farmer']))
        user.password_hash=hash_password('6492')
        db.add(StaffPinState(user_id=user.id,pin_enabled_at=ds.now()))
        db.flush()
        user,dairy,member=ds.active_identity(db,user.id,ids['dairy'],'FARMER')
        resp=Response()
        old=ds.issue(db,resp,user,dairy,member)
        row=db.get(DeviceAuthSession,jwt.decode(old['access_token'],options={'verify_signature':False})['sid'])
        row.idle_until=ds.now()-timedelta(minutes=5)
        if invalid=='expired': row.expires_at=ds.now()-timedelta(seconds=1)
        if invalid=='revoked': row.revoked_at=ds.now()
        if invalid=='phone_changed': db.get(type(farmer),farmer.id).phone='9876543211'
        if invalid=='credential_changed': user.password_hash=hash_password('8492')
        db.commit()
    raw=resp.headers['set-cookie'].split(';',1)[0].split('=',1)[1]
    c.cookies.set(ds.cookie_name('farmer'),raw,path=ds.cookie_path('farmer'))
    result=c.post(MIGRATE)
    if invalid:
        assert result.status_code==401
        assert c.post(REFRESH).status_code==401
    else:
        assert_farmer(c,result)
        assert_farmer(c,c.post(REFRESH))
        assert c.post('/api/auth/device-session/farmer/refresh').status_code==401
        c.cookies.set(ds.cookie_name('farmer'),raw,path=ds.cookie_path('farmer'))
        assert c.post(MIGRATE).status_code==401

def test_former_pin_farmer_can_use_fresh_invite_after_old_cookie_expires(pilot):
    c, Session, ids = pilot
    with Session() as db:
        user,_=onboarding.create_farmer_account(db,SimpleNamespace(phone='9876543210',
            dairy_id=ids['dairy'],farmer_id=ids['farmer']))
        user.password_hash=hash_password('6492')
        db.add(StaffPinState(user_id=user.id,pin_enabled_at=ds.now()))
        db.commit()
    invite = make_invite(Session,ids)
    assert_farmer(c,c.post(BASE+'/claim',json={'invite':invite}))
    assert_farmer(c,c.post(REFRESH))


def test_v462_install_migrates_path_cookie_and_survives_relaunch(pilot):
    c, Session, ids = pilot
    invite = make_invite(Session,ids)
    assert_farmer(c,c.post(BASE+'/claim',json={'invite':invite}))
    old=c.cookies.get('dairyai_farmer_refresh')
    assert old and c.cookies.get('dairyai_farmer_device')==old
    # Independently exercise migration from the path cookie and a cold launch
    # retaining only the new root cookie (no JWT/sessionStorage).
    with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as launch:
        launch.cookies.set('dairyai_farmer_refresh',old,path='/api/v3/onboarding/session')
        assert_farmer(launch,launch.post(REFRESH))
        root=launch.cookies.get('dairyai_farmer_device')
        assert root==old
    with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as launch:
        launch.cookies.set('dairyai_farmer_device',root,path='/')
        assert_farmer(launch,launch.post(REFRESH))
        assert launch.post('/api/v3/onboarding/session/logout').status_code==200
        assert launch.post(REFRESH).status_code==401
