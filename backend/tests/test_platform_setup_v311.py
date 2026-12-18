"""Platform-only setup; person-bound, one-use, 24-hour invitation security tests."""
import sys
from urllib.parse import urlparse,parse_qs
from datetime import timedelta
import pytest


@pytest.fixture
def pilot(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL',f'sqlite:///{tmp_path / "v311.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY','v311-admin-test-'+'x'*64)
    monkeypatch.setenv('OTP_HASH_PEPPER','v311-otp-test-'+'y'*64)
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://localhost:8000')
    for name in list(sys.modules):
        if name == 'app' or name.startswith('app.'):
            del sys.modules[name]
    from app.database import Base,engine,SessionLocal
    from app import models
    from app.models import User, PlatformAdministrator
    from app.main import app
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        reg=client.post('/api/auth/register',json={
            'dairy_name':'Pilot One','dairy_code':'PILOTONE',
            'name':'Administrator','email':'admin@pilot.test',
            'password':'test-owner-password-12345'})
        assert reg.status_code==201,reg.text
        owner={'Authorization':'Bearer '+reg.json()['access_token']}
        dairy_id=reg.json()['dairy']['id']
        with SessionLocal() as db:
            user=db.query(User).filter_by(email='admin@pilot.test').one()
            db.add(PlatformAdministrator(user_id=user.id,active=True))
            db.commit()
        login=client.post('/api/platform/login',json={'identifier':'admin@pilot.test','password':'test-owner-password-12345'})
        assert login.status_code==200,login.text
        platform={'Authorization':'Bearer '+login.json()['access_token']}
        yield client,dairy_id,owner,platform,SessionLocal
    engine.dispose()


def api(dairy_id,tail):
    return f'/api/platform/dairies/{dairy_id}/setup'+tail


def new_farmer(pilot,phone='9876543210'):
    client,dairy,owner,admin,_=pilot
    response=client.post(api(dairy,'/farmers'),headers=admin,json={'name':'सीमा पाटील','phone':phone})
    assert response.status_code==201,response.text
    return response.json()['id']


def invite(pilot,farmer_id):
    client,dairy,owner,admin,_=pilot
    response=client.post(api(dairy,f'/farmers/{farmer_id}/invite'),headers=admin)
    assert response.status_code==200,response.text
    assert response.json()['expires_in_hours']==24
    token=parse_qs(urlparse(response.json()['url']).query)['invite'][0]
    return token


def test_owner_cannot_manage_provisioning_and_platform_only(pilot):
    client,dairy,owner,admin,_=pilot
    assert client.post('/api/v3/onboarding/admin/farmers',headers=owner,
        json={'name':'Wrong Role','phone':'9876543210'}).status_code==403
    assert client.get('/api/v3/onboarding/admin/farmers',headers=owner).status_code==403
    assert client.post(api(dairy,'/farmers'),headers=owner,
        json={'name':'Wrong Role','phone':'9876543210'}).status_code in (401,403)
    assert client.post(api(dairy,'/farmers'),json={'name':'No Admin','phone':'9876543210'}).status_code in (401,403)
    farmer=new_farmer(pilot)
    assert client.post(f'/api/v3/onboarding/admin/farmers/{farmer}/invite',headers=owner).status_code==403


def test_one_use_phone_bound_and_reissue_invalidates_old_link(pilot):
    client,dairy,owner,admin,_=pilot
    farmer=new_farmer(pilot)
    first=invite(pilot,farmer)
    second=invite(pilot,farmer)
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':first}).status_code==404
    assert client.post('/api/v3/onboarding/otp/start',json={'invite':first,'phone':'9876543210'}).status_code==400
    assert client.post('/api/v3/onboarding/otp/start',json={'invite':second,'phone':'9876543211'}).status_code==403
    correct=client.post('/api/v3/onboarding/otp/start',json={'invite':second,'phone':'9876543210'})
    assert correct.status_code==200,correct.text
    verify=client.post('/api/v3/onboarding/otp/verify',json={
        'challenge_id':correct.json()['challenge_id'],'code':correct.json()['dev_otp']})
    assert verify.status_code==200,verify.text
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+verify.json()['access_token']}).json()['farmer_id']==farmer
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':second}).status_code==404
    assert client.post('/api/v3/onboarding/otp/verify',json={
        'challenge_id':correct.json()['challenge_id'],'code':correct.json()['dev_otp']}).status_code==401


def test_revocation_deactivation_preserves_customer_and_blocks_login(pilot):
    client,dairy,owner,admin,SessionLocal=pilot
    from app.models import Customer
    farmer=new_farmer(pilot)
    link=invite(pilot,farmer)
    revoked=client.post(api(dairy,f'/farmers/{farmer}/revoke'),headers=admin)
    assert revoked.status_code==200 and revoked.json()['revoked']==1
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':link}).status_code==404
    active_link=invite(pilot,farmer)
    closed=client.put(api(dairy,f'/farmers/{farmer}/status'),headers=admin,json={'active':False})
    assert closed.status_code==200
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':active_link}).status_code==404
    with SessionLocal() as db:
        row=db.query(Customer).filter_by(id=farmer,dairy_id=dairy).one()
        assert not row.active
    assert client.put(api(dairy,f'/farmers/{farmer}/status'),headers=admin,json={'active':True}).status_code==200
    assert client.post('/api/v3/onboarding/otp/start',json={'invite':active_link,'phone':'9876543210'}).status_code==400


def test_invitation_snapshot_stops_phone_change_and_expiration(pilot):
    client,dairy,owner,admin,SessionLocal=pilot
    from app.models import FarmerInvite,Customer
    farmer=new_farmer(pilot)
    link=invite(pilot,farmer)
    from app.routes.onboarding import now
    with SessionLocal() as db:
        row=db.query(Customer).filter_by(id=farmer).one()
        row.phone='9876543211' # another admin edit path bypassed onboarding revoke
        db.commit()
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':link}).status_code==404
    assert client.post('/api/v3/onboarding/otp/start',json={'invite':link,'phone':'9876543211'}).status_code==403
    new=invite(pilot,farmer)
    with SessionLocal() as db:
        item=db.query(FarmerInvite).filter_by(token_hash=__import__('hashlib').sha256(new.encode()).hexdigest()).one()
        item.expires_at=now()-timedelta(seconds=1)
        db.commit()
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':new}).status_code==404
    assert client.post('/api/v3/onboarding/otp/start',json={'invite':new,'phone':'9876543211'}).status_code==400


def test_platform_csv_import_atomic(pilot):
    client,dairy,owner,admin,_=pilot
    csv_data='name,phone,village\nFarmer One,9876543210,North\nFarmer Two,9876543211,South\n'
    good=client.post(api(dairy,'/farmers/import'),headers=admin,files={'file':('farmers.csv',csv_data,'text/csv')})
    assert good.status_code==200,good.text
    assert good.json()['imported']==2
    bad=client.post(api(dairy,'/farmers/import'),headers=admin,files={'file':('bad.csv','name,phone\nThird,9876543212\nFourth,9876543211\n','text/csv')})
    assert bad.status_code==200 and bad.json()['imported']==0
    assert client.get(api(dairy,'/farmers'),headers=admin).json()['total']==2


def test_platform_selected_dairy_isolation(pilot):
    client,dairy,owner,admin,_=pilot
    farmer=new_farmer(pilot)
    another=client.post('/api/auth/register',json={'dairy_name':'Other','dairy_code':'PILOTTWO',
        'name':'Other owner','email':'other@pilot.test','password':'long-secret-1234567'}).json()['dairy']['id']
    assert client.post(api(another,f'/farmers/{farmer}/invite'),headers=admin).status_code==404
    assert client.put(api(another,f'/farmers/{farmer}/status'),headers=admin,json={'active':False}).status_code==404
