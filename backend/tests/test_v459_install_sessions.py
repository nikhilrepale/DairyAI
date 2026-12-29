"""API integration: real cookies and DB, including isolated iOS browser storage."""
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit
import jwt
from fastapi.testclient import TestClient
from app.main import app
from app.models import Dairy, User, FarmerInvite, DeviceAuthSession
from app.routes.onboarding import invite
from app.services import device_sessions as ds
from types import SimpleNamespace
from test_whatsapp_magic_and_collector_password import pilot, api_token
from pydantic import ValidationError
import pytest

def test_install_then_pin_staff_roles(pilot):
    client, Session, ids = pilot
    owner = api_token(client,'owner@sample.invalid','Owner2026')
    admin = client.post('/api/platform/login',json={'identifier':'admin@sample.invalid','password':'LongAdminPassword123'}).json()['access_token']
    authorization = {'Authorization':'Bearer '+owner}
    collector = client.post('/api/v3/owner/collectors',json={'name':'Milk Collector','phone':'9567890123','center_id':ids['center'],'password':'Milk2026'},headers=authorization)
    assert collector.status_code == 201,collector.text
    collector_id = collector.json()['user_id']
    coll = client.post(f'/api/v3/owner/collectors/{collector_id}/invite',headers=authorization)
    assert coll.status_code == 200,coll.text
    # Existing pilot owner has no phone; use a valid phone for invite.
    with Session() as db:
        db.get(User,ids['owner']).phone='9654321098'
        db.commit()
        ctx=SimpleNamespace(platform_admin=True,dairy=db.get(Dairy,ids['dairy']),user=db.get(User,ids['admin']))
        farmer=invite(ids['farmer'],None,ctx,db)
    staff=client.post(f'/api/platform/dairies/{ids["dairy"]}/staff/{ids["owner"]}/invite',headers={'Authorization':'Bearer '+admin})
    assert staff.status_code==200,staff.text
    secrets={'owner':parse_qs(urlsplit(staff.json()['url']).fragment)['invite'][0],
             'collector':parse_qs(urlsplit(coll.json()['url']).fragment)['invite'][0],
             'farmer':parse_qs(urlsplit(farmer['url']).query)['invite'][0]}
    for role in ('owner','collector'):
        token=secrets[role]
        base='/api/auth/install/'+role
        # Android: share cookie jar; iOS: standalone app has an isolated jar.
        bridge=client.post(base+'/prepare',json={'invite':token})
        assert bridge.status_code==200,bridge.text
        code=bridge.json()['code']
        assert client.post(base+'/info',json={}).status_code==200
        with TestClient(app,base_url='https://my-temporary.trycloudflare.com') as installed:
            check=installed.post(base+'/info',json={'code':code})
            assert check.status_code==200,check.text
            assert installed.post(base+'/activate',json={'code':code,'pin':'6492','confirm_pin':'7294'}).status_code==422
            activated=installed.post(base+'/activate',json={'code':code,'pin':'6492','confirm_pin':'6492'})
            assert activated.status_code==200,activated.text
            data=activated.json(); claims=jwt.decode(data['access_token'],options={'verify_signature':False})
            assert claims['exp']-claims['iat']==600 and claims['sid'] and claims['role']==role.upper()
            assert installed.get('/api/v3/me',headers={'Authorization':'Bearer '+data['access_token']}).status_code==200
            assert installed.post(base+'/activate',json={'code':code,'pin':'6492','confirm_pin':'6492'}).status_code==410
            refresh='/api/auth/device-session/'+role
            first=installed.cookies.get(ds.cookie_name(role))
            renewed=installed.post(refresh+'/refresh')
            assert renewed.status_code==200,renewed.text
            assert installed.cookies.get(ds.cookie_name(role)) != first
            assert installed.post('/api/auth/device-session/'+('collector' if role!='collector' else 'farmer')+'/refresh').status_code==401
            assert installed.post(refresh+'/logout').status_code==200
            assert installed.post(refresh+'/refresh').status_code==401
            assert installed.get('/api/v3/me',headers={'Authorization':'Bearer '+renewed.json()['access_token']}).status_code==401
            assert installed.post('/api/auth/device-pin-login',json={'role':role,'pin':'6492'}).status_code==200
            with Session() as db:
                rows=db.query(DeviceAuthSession).filter_by(role=role.upper(),revoked_at=None).all()
                for row in rows:row.idle_until=ds.now()-timedelta(seconds=1)
                db.commit()
            assert installed.post(refresh+'/refresh').status_code==401
        assert client.post(base+'/info',json={'code':code}).status_code==410

def test_milk_inputs_one_decimal():
    from app.routes.owner_workflow import PrepareIn
    from app.routes.collector_sync import SyncItem
    from datetime import date
    from uuid import uuid4
    data=dict(expected_version=1,quantity_litres='4.0',fat='3.5',snf='8.5')
    assert PrepareIn(**data).quantity_litres==4
    for field in ('quantity_litres','fat','snf'):
        with pytest.raises(ValidationError):PrepareIn(**{**data,field:'4.12'})
    coll=dict(client_request_id=uuid4(),farmer_id=1,collection_date=date.today(),shift='morning',milk_type='cow',operation='CREATE',quantity_litres='4.1',input_precision=1)
    assert SyncItem(**coll).collector_fat is None
    with pytest.raises(ValidationError):SyncItem(**{**coll,'quantity_litres':'4.12'})

def test_all_role_shells_and_assets_are_served(pilot):
    client,_,_=pilot
    for role in ('owner','collector','farmer'):
        html=client.get('/'+role+'/')
        assert html.status_code==200
        files=['/install-flow.js','/ecosystem/milk-decimal.js','/ecosystem/activation-v459.css']
        if role!='farmer':files.append('/device-session.js')
        else:assert '/device-session.js?' not in html.text
        for file in files:
            assert file+'?v='+client.get('/api/version').json()['release'] in html.text
            assert client.get(file).status_code==200
    worker=client.get('/service-worker.js')
    assert worker.status_code==200 and ('const RELEASE = "'+client.get('/api/version').json()['release']+'"') in worker.text
