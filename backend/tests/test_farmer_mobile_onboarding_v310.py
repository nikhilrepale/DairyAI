"""Real API security and ease-of-use flows using fictional dairy accounts."""
import sys

import pytest


@pytest.fixture
def app_client(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL',f'sqlite:///{tmp_path / "onboard.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY','v310-onboarding-test-'+'p'*48)
    monkeypatch.setenv('OTP_HASH_PEPPER','v310-otp-test-pepper-'+'r'*48)
    monkeypatch.setenv('FARMER_SMS_OTP_ENABLED', '1')
    monkeypatch.setenv('OTP_DEV_ECHO','1')
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://localhost:8000')
    for module in list(sys.modules):
        if module=='app' or module.startswith('app.'):
            del sys.modules[module]
    from app.database import Base, engine
    from app import models  # noqa: F401
    from app.main import app
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    with TestClient(app) as client:
        yield client
    engine.dispose()


class AdminHeader(dict):
    def __init__(self,token,dairy_id):
        super().__init__({'Authorization':'Bearer '+token})
        self.dairy_id=dairy_id


def setup(auth,path):
    return f'/api/platform/dairies/{auth.dairy_id}/setup'+path


def owner(client,code):
    response=client.post('/api/auth/register',json={
        'dairy_name':'Milk Cooperative '+code,'dairy_code':code,
        'name':'Manager '+code,'email':f'{code.lower()}@example.com',
        'password':'sample-long-secret-1234'})
    assert response.status_code==201,response.text
    from app.database import SessionLocal
    from app.models import User,PlatformAdministrator
    with SessionLocal() as db:
        user=db.query(User).filter_by(email=f'{code.lower()}@example.com').one()
        db.add(PlatformAdministrator(user_id=user.id,active=True))
        db.commit()
    result=client.post('/api/platform/login',json={
        'identifier':f'{code.lower()}@example.com','password':'sample-long-secret-1234'})
    assert result.status_code==200,result.text
    return AdminHeader(result.json()['access_token'],response.json()['dairy']['id'])

def add(client,auth,phone='9876543210',name='सुनीता पाटील'):
    r=client.post(setup(auth,'/farmers'),headers=auth,json={'name':name,'phone':phone})
    assert r.status_code==201,r.text
    return r.json()['id']


def activate(client,auth,farmer,phone='9876543210'):
    r=client.post(setup(auth,f'/farmers/{farmer}/invite'),headers=auth)
    assert r.status_code==200,r.text
    from urllib.parse import parse_qs,urlparse
    invite=parse_qs(urlparse(r.json()['url']).query)['invite'][0]
    preview=client.get('/api/v3/onboarding/invite/preview',params={'invite':invite})
    assert preview.status_code==200
    otp=client.post('/api/v3/onboarding/otp/start',json={'invite':invite,'phone':phone})
    assert otp.status_code==200,otp.text
    verify=client.post('/api/v3/onboarding/otp/verify',json={
        'challenge_id':otp.json()['challenge_id'],'code':otp.json()['dev_otp']})
    assert verify.status_code==200,verify.text
    return invite,verify.json()['access_token']


def test_farmer_invitation_login_refresh_and_soft_delete(app_client):
    client=app_client
    admin=owner(client,'DAIRY-A')
    fid=add(client,admin)
    invite,access=activate(client,admin,fid)
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+access}).json()['farmer_id']==fid
    assert client.get('/api/v3/onboarding/invite/preview',params={'invite':invite}).status_code==404
    r=client.post('/api/v3/onboarding/session/refresh')
    assert r.status_code==200,r.text
    assert r.json()['role']=='FARMER'
    assert client.post('/api/v3/onboarding/session/refresh').status_code==200 # cookie rotated
    status=client.put(setup(admin,f'/farmers/{fid}/status'),headers=admin,json={'active':False})
    assert status.status_code==200
    assert 'preserved' in status.json()['message']
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+access}).status_code==403
    assert client.post('/api/v3/onboarding/session/refresh').status_code==401
    reactivate=client.put(setup(admin,f'/farmers/{fid}/status'),headers=admin,json={'active':True})
    assert reactivate.status_code==200
    # Reactivating does not automatically restore revoked access.
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+access}).status_code==403


def test_dairy_isolation_and_phone_change(app_client):
    client=app_client
    a=owner(client,'DAIRY-A')
    b=owner(client,'DAIRY-B')
    fid=add(client,a)
    assert client.post(setup(b,f'/farmers/{fid}/invite'),headers=b).status_code==404
    assert client.put(setup(b,f'/farmers/{fid}/status'),headers=b,json={'active':False}).status_code==404
    _,access=activate(client,a,fid)
    updated=client.put(setup(a,f'/farmers/{fid}'),headers=a,
                       json={'name':'सुनीता पाटील','phone':'9876543212','village':'Pune'})
    assert updated.status_code==200
    assert client.get('/api/v3/me',headers={'Authorization':'Bearer '+access}).status_code==403
    new_invite=client.post(setup(a,f'/farmers/{fid}/invite'),headers=a).json()['url']
    from urllib.parse import urlparse,parse_qs
    token=parse_qs(urlparse(new_invite).query)['invite'][0]
    assert client.post('/api/v3/onboarding/otp/start',json={'phone':'9876543210','invite':token}).status_code==403


def test_otp_wrong_codes_replay_and_rate_limit(app_client):
    client=app_client
    admin=owner(client,'DAIRY-A')
    fid=add(client,admin)
    url=client.post(setup(admin,f'/farmers/{fid}/invite'),headers=admin).json()['url']
    from urllib.parse import parse_qs,urlparse
    invite=parse_qs(urlparse(url).query)['invite'][0]
    start=client.post('/api/v3/onboarding/otp/start',json={'invite':invite,'phone':'9876543210'}).json()
    again=client.post('/api/v3/onboarding/otp/start',json={'invite':invite,'phone':'9876543210'})
    assert again.status_code==429
    for _ in range(5):
        wrong='000000' if start['dev_otp']!='000000' else '111111'
        r=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':start['challenge_id'],'code':wrong})
        assert r.status_code==401
    correct=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':start['challenge_id'],'code':start['dev_otp']})
    assert correct.status_code==401


def test_unregistered_mobile_does_not_get_access(app_client):
    client=app_client
    owner(client,'DAIRY-A')
    start=client.post('/api/v3/onboarding/otp/start',json={'phone':'9876543210'})
    assert start.status_code==200
    assert 'dev_otp' not in start.json()
    verify=client.post('/api/v3/onboarding/otp/verify',json={'challenge_id':start.json()['challenge_id'],'code':'123456'})
    assert verify.status_code==401


def test_bulk_import_atomic_and_duplicate_handling(app_client):
    client=app_client
    admin=owner(client,'DAIRY-A')
    csv_data='name,phone,village\nFarmer One,9876543210,North\nFarmer Two,9876543211,South\n'
    good=client.post(setup(admin,'/farmers/import'),headers=admin,
                     files={'file':('farmers.csv',csv_data.encode('utf-8'),'text/csv')})
    assert good.status_code==200,good.text
    assert good.json()['imported']==2
    bad=client.post(setup(admin,'/farmers/import'),headers=admin,
        files={'file':('bad.csv',b'name,phone\nFarmer 3,9876543212\nFarmer 4,9876543211\n','text/csv')})
    assert bad.status_code==200,bad.text
    assert bad.json()['imported']==0 and bad.json()['total_errors']==1
    farmers=client.get(setup(admin,'/farmers'),headers=admin).json()
    assert farmers['total']==2


def test_local_dev_invitation_origin_default_and_private_lan(app_client, monkeypatch):
    client=app_client
    auth=owner(client,'DAIRY-LOCAL')
    fid=add(client,auth)
    monkeypatch.delenv('PUBLIC_APP_BASE_URL',raising=False)
    local=client.post(setup(auth,f'/farmers/{fid}/invite'),headers=auth)
    assert local.status_code==200,local.text
    assert local.json()['url'].startswith('http://localhost:8000/onboarding/join.html?invite=')
    assert local.json()['local_only'] is True
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://192.168.1.20:8000')
    lan=client.post(setup(auth,f'/farmers/{fid}/invite'),headers=auth)
    assert lan.status_code==200,lan.text
    assert lan.json()['url'].startswith('http://192.168.1.20:8000/onboarding/join.html?invite=')
    assert lan.json()['local_only'] is False


def test_invitation_origin_rejects_insecure_public_deployments(app_client, monkeypatch):
    client=app_client
    auth=owner(client,'DAIRY-ORIGIN')
    fid=add(client,auth)
    endpoint=setup(auth,f'/farmers/{fid}/invite')
    monkeypatch.setenv('DAIRYAI_ENV','production')
    for base in ('', 'http://localhost:8000', 'http://192.168.1.20:8000',
                 'https://dairy.example.in/evil', 'https://user:pass@dairy.example.in'):
        monkeypatch.setenv('PUBLIC_APP_BASE_URL',base)
        result=client.post(endpoint,headers=auth)
        assert result.status_code==503,(base,result.text)
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','https://dairy.example.in')
    good=client.post(endpoint,headers=auth)
    assert good.status_code==200,good.text
    assert good.json()['local_only'] is False
    monkeypatch.setenv('DAIRYAI_ENV','development')
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','http://example.com')
    assert client.post(endpoint,headers=auth).status_code==503
