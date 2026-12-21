"""A fresh Render database must allow a Platform Admin to onboard its first owner."""
import sys

import pytest


@pytest.fixture
def first_dairy_client(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'first_dairy.db'))
    monkeypatch.setenv('JWT_SECRET_KEY','test-only-platform-admin-secret-'+'a'*48)
    monkeypatch.setenv('PUBLIC_APP_BASE_URL','https://dairyai-demo.example.invalid')
    for module in list(sys.modules):
        if module=='app' or module.startswith('app.'):
            del sys.modules[module]
    from app.database import Base,engine,SessionLocal
    import app.models
    from app.models import PlatformAdministrator,User
    from app.security import hash_password
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        admin=User(name='Test Platform Admin',email='admin@demo.invalid',
                   password_hash=hash_password('not-a-real-admin-password-1234'),active=True)
        db.add(admin)
        db.flush()
        db.add(PlatformAdministrator(user_id=admin.id,active=True))
        db.commit()
    from app.main import app
    from fastapi.testclient import TestClient
    with TestClient(app) as client:
        response=client.post('/api/platform/login',json={
            'identifier':'admin@demo.invalid','password':'not-a-real-admin-password-1234'})
        assert response.status_code==200,response.text
        headers={'Authorization':'Bearer '+response.json()['access_token']}
        yield client,headers,SessionLocal
    engine.dispose()


def test_platform_admin_creates_first_dairy_and_whatsapp_owner(first_dairy_client):
    client,headers,SessionLocal=first_dairy_client
    assert client.get('/api/platform/dairies',headers=headers).json()['dairies']==[]
    body={'dairy_name':'First Demo Dairy','dairy_code':'DEMO01',
          'owner_name':'First Demo Owner','owner_phone':'9876543210',
          'owner_email':'owner@demo.invalid'}
    assert client.post('/api/platform/dairies',json=body).status_code==401
    created=client.post('/api/platform/dairies',headers=headers,json=body)
    assert created.status_code==201,created.text
    dairy_id=created.json()['dairy']['id']
    user_id=created.json()['owner']['user_id']
    dairies=client.get('/api/platform/dairies',headers=headers).json()['dairies']
    assert len(dairies)==1
    assert dairies[0]['code']=='DEMO01'
    assert dairies[0]['owners'][0]['name']=='First Demo Owner'
    staff=client.get(f'/api/platform/dairies/{dairy_id}/staff',headers=headers)
    assert staff.status_code==200,staff.text
    assert staff.json()['owners'][0]['activation']=='NOT_INVITED'
    invite=client.post(f'/api/platform/dairies/{dairy_id}/staff/{user_id}/invite',headers=headers)
    assert invite.status_code==200,invite.text
    assert invite.json()['url'].startswith('https://dairyai-demo.example.invalid/owner/activate?invite=1#invite=')
    assert 'First Demo Owner' in invite.json()['message']
    assert invite.json()['phone']=='9876543210'
    from app.models import Dairy,DairyMembership,User
    from app.security import verify_password
    with SessionLocal() as db:
        assert db.query(Dairy).count()==1
        assert db.query(DairyMembership).filter_by(dairy_id=dairy_id,user_id=user_id,role='OWNER').count()==1
        owner=db.get(User,user_id)
        assert owner.password_hash!='9876543210'
        assert not verify_password('1234',owner.password_hash)


def test_duplicate_and_invalid_owner_inputs_are_rejected_without_partial_dairy(first_dairy_client):
    client,headers,SessionLocal=first_dairy_client
    body={'dairy_name':'Demo One','dairy_code':'SAMPLE1',
          'owner_name':'Demo Owner','owner_phone':'9876543210'}
    response=client.post('/api/platform/dairies',headers=headers,json={**body,'owner_phone':'100'})
    assert response.status_code==422,response.text
    assert client.get('/api/platform/dairies',headers=headers).json()['dairies']==[]
    assert client.post('/api/platform/dairies',headers=headers,json=body).status_code==201
    assert client.post('/api/platform/dairies',headers=headers,json=body).status_code==409
    duplicate_mobile=client.post('/api/platform/dairies',headers=headers,json={
        **body,'dairy_code':'SAMPLE2'})
    assert duplicate_mobile.status_code==409,duplicate_mobile.text
    assert len(client.get('/api/platform/dairies',headers=headers).json()['dairies'])==1


def test_admin_adds_second_owner_to_existing_dairy(first_dairy_client):
    client,headers,_=first_dairy_client
    created=client.post('/api/platform/dairies',headers=headers,json={
        'dairy_name':'Two Owners Dairy','dairy_code':'TWO001',
        'owner_name':'Owner One','owner_phone':'9876543210'})
    assert created.status_code==201,created.text
    dairy_id=created.json()['dairy']['id']
    second=client.post(f'/api/platform/dairies/{dairy_id}/owners',headers=headers,json={
        'owner_name':'Owner Two','owner_phone':'9876543211'})
    assert second.status_code==201,second.text
    assert len(client.get(f'/api/platform/dairies/{dairy_id}/staff',headers=headers).json()['owners'])==2
    assert client.post('/api/platform/dairies/99999/owners',headers=headers,json={
        'owner_name':'Other Owner','owner_phone':'9876543212'}).status_code==404
