"""V3.12 partial-batch, reconciliation, collector ownership and authentication tests."""
import sys
from datetime import date
from uuid import uuid4

import pytest


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', f'sqlite:///{tmp_path / "sync312.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY', 'v312-tests-' + 'x' * 55)
    monkeypatch.setenv('OTP_HASH_PEPPER', 'v312-otp-' + 'y' * 55)
    monkeypatch.setenv('DAIRYAI_ENV', 'development')
    for name in list(sys.modules):
        if name == 'app' or name.startswith('app.'):
            del sys.modules[name]
    from app.database import Base, engine, SessionLocal
    from app.models import (Dairy, User, DairyMembership, Customer,
                            DairyCenter, CenterCollector, CenterFarmer, FarmerMasterProfile)
    from app.security import hash_password, create_access_token
    from app.main import app
    from fastapi.testclient import TestClient
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        dairy = Dairy(name='Milk Dairy', dairy_code='SYNC312', preferred_language='mr')
        other = Dairy(name='Other Dairy', dairy_code='OTHER312')
        db.add_all([dairy, other]); db.flush()
        collector = User(name='Collector', email='collector@tests.invalid', password_hash=hash_password('long-password-123'))
        owner = User(name='Owner', email='owner@tests.invalid', password_hash=hash_password('long-password-123'))
        collector2 = User(name='Other Collector',email='collector2@tests.invalid',password_hash=hash_password('long-password-123'))
        db.add_all([collector,owner,collector2]);db.flush()
        db.add_all([DairyMembership(dairy_id=dairy.id,user_id=collector.id,role='COLLECTOR'),
                    DairyMembership(dairy_id=dairy.id,user_id=collector2.id,role='COLLECTOR'),
                    DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER')])
        center = DairyCenter(dairy_id=dairy.id,code='C1',name='Village One')
        center2 = DairyCenter(dairy_id=dairy.id,code='C2',name='Village Two')
        db.add_all([center,center2]);db.flush()
        db.add_all([CenterCollector(dairy_id=dairy.id,user_id=collector.id,center_id=center.id),
                    CenterCollector(dairy_id=dairy.id,user_id=collector2.id,center_id=center2.id)])
        farmers=[]
        for code in ('101','102'):
            f=Customer(dairy_id=dairy.id,code=code,name='Farmer '+code,active=True);db.add(f);db.flush();farmers.append(f)
            db.add(CenterFarmer(dairy_id=dairy.id,farmer_id=f.id,center_id=center.id))
            db.add(FarmerMasterProfile(dairy_id=dairy.id,farmer_id=f.id,milk_category='COW1'))
        foreign=Customer(dairy_id=other.id,code='X1',name='Other Farmer',active=True);db.add(foreign);db.flush()
        tokens={label: create_access_token(user.id,dairy.id,password_hash=user.password_hash) for label,user in
                [('collector',collector),('owner',owner),('collector2',collector2)]}
        ids=[f.id for f in farmers]; foreign_id=foreign.id;db.commit()
    with TestClient(app) as client:
        yield client,tokens,ids,foreign_id,SessionLocal
    engine.dispose()


def header(tokens,role='collector'):
    return {'Authorization':'Bearer '+tokens[role]}


def item(farmer, litres='8.500', *, key=None,operation='CREATE',collection_id=None,expected_version=None):
    value={'client_request_id':str(key or uuid4()),'farmer_id':farmer,
           'collection_date':date.today().isoformat(),'shift':'morning',
           'milk_type':'cow','quantity_litres':litres,'operation':operation}
    if collection_id is not None: value['collection_id']=collection_id
    if expected_version is not None: value['expected_version']=expected_version
    return value


def test_bootstrap_auth_scope_and_partial_batch(env):
    client,tokens,ids,foreign,SessionLocal=env
    url='/api/v3/collector/offline/bootstrap'
    assert client.get(url).status_code==401
    assert client.get(url,headers=header(tokens,'owner')).status_code==403
    bootstrap=client.get(url,headers=header(tokens)).json()
    assert bootstrap['center']['name']=='Village One'
    assert {f['id'] for f in bootstrap['farmers']}==set(ids)
    assert client.get(url,headers=header(tokens,'collector2')).json()['farmers']==[]
    a,b=item(ids[0]),item(ids[1])
    batch=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[a,b]})
    assert batch.status_code==200,batch.text
    assert batch.json()['confirmed']==2
    assert len(batch.json()['results'])==2
    from app.models import V3MilkCollection,V3Notification,V3OutboxEvent
    with SessionLocal() as db:
        assert db.query(V3MilkCollection).count()==2
        # Collected milk is held for owner review, not sent to farmers early.
        assert {r.delivery_state for r in db.query(V3MilkCollection)}=={'CHECK'}
        assert db.query(V3Notification).count()==0
        assert db.query(V3OutboxEvent).count()==0
    again=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[a,b]})
    assert again.status_code==200 and again.json()['confirmed']==2
    with SessionLocal() as db:
        assert db.query(V3MilkCollection).count()==2
        # Collected milk is held for owner review, not sent to farmers early.
        assert {r.delivery_state for r in db.query(V3MilkCollection)}=={'CHECK'}
        assert db.query(V3Notification).count()==0
        assert db.query(V3OutboxEvent).count()==0
    reconcile=client.post('/api/v3/collector/collections/reconcile',headers=header(tokens),json={'entries':[a,b]})
    assert [x['state'] for x in reconcile.json()['results']]==['confirmed','confirmed']
    collision=item(ids[0],'9.500')
    assert client.post('/api/v3/collector/collections/reconcile',headers=header(tokens),json={'entries':[collision]}).json()['results'][0]['state']=='conflict'
    p=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[collision]})
    assert p.json()['results'][0]['state']=='conflict'
    assert client.post('/api/v3/collector/collections/batch',headers=header(tokens,'owner'),json={'entries':[collision]}).status_code==403
    assert client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[item(foreign)]}).json()['results'][0]['state']=='conflict'
    assert client.post('/api/v3/collector/collections/batch',headers=header(tokens,'collector2'),json={'entries':[item(ids[0])]}).json()['results'][0]['state']=='conflict'


def test_correction_reconciliation_and_conflict(env):
    client,tokens,ids,foreign,SessionLocal=env
    url='/api/v3/collector/collections/batch'
    original=item(ids[0]);created=client.post(url,headers=header(tokens),json={'entries':[original]}).json()['results'][0]['record']
    correction=item(ids[0],'7.250',operation='CORRECT',collection_id=created['id'],expected_version=created['version'])
    before=client.post('/api/v3/collector/collections/reconcile',headers=header(tokens),json={'entries':[correction]})
    assert before.json()['results'][0]['state']=='missing'
    updated=client.post(url,headers=header(tokens),json={'entries':[correction]})
    assert updated.json()['confirmed']==1
    confirm=client.post('/api/v3/collector/collections/reconcile',headers=header(tokens),json={'entries':[correction]})
    assert confirm.json()['results'][0]['state']=='confirmed'
    assert confirm.json()['results'][0]['record']['litres']=='7.250'
    second=client.post(url,headers=header(tokens),json={'entries':[correction]})
    assert second.json()==updated.json()  # v429 durable correction receipt
    from app.models import V3MilkCollection
    with SessionLocal() as db:
        record=db.query(V3MilkCollection).one()
        assert str(record.quantity_litres)=='7.250'
        assert record.version==created['version']+1
    denied=client.post('/api/v3/collector/collections/reconcile',headers=header(tokens,'collector2'),json={'entries':[correction]})
    assert denied.json()['results'][0]['state']=='conflict'


def test_batch_validation_prevents_duplicate_items(env):
    client,tokens,ids,_,_=env
    a=item(ids[0]);b=item(ids[0]);b['quantity_litres']='9.000'
    dup=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[a,b]})
    assert dup.status_code==422
    empty=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[]})
    assert empty.status_code==422
    too_many=client.post('/api/v3/collector/collections/batch',headers=header(tokens),json={'entries':[item(ids[0])]*101})
    assert too_many.status_code==422


def test_collector_pwa_files_served(env):
    client, *_ = env
    page = client.get('/ecosystem/collector.html')
    assert page.status_code == 200
    assert 'collector-offline.js' in page.text
    assert '/collector/manifest.webmanifest' in page.text
    script = client.get('/ecosystem/collector-offline.js')
    assert script.status_code == 200
    assert 'indexedDB' in script.text
    manifest = client.get('/collector/manifest.webmanifest')
    assert manifest.status_code == 200
    assert manifest.json()['start_url'] == '/collector/'
    worker = client.get('/service-worker.js')
    assert worker.status_code == 200
    assert '/ecosystem/collector-offline.js' in worker.text


def test_mixed_batch_reports_partial_success_without_overwrite(env):
    client, tokens, ids, _, SessionLocal = env
    url='/api/v3/collector/collections/batch'
    initial=item(ids[0],'8.500')
    assert client.post(url,headers=header(tokens),json={'entries':[initial]}).json()['confirmed']==1
    conflict=item(ids[0],'9.000')
    valid=item(ids[1],'6.500')
    mixed=client.post(url,headers=header(tokens),json={'entries':[conflict,valid]})
    assert mixed.status_code==200,mixed.text
    assert mixed.json()['confirmed']==1
    assert mixed.json()['needs_review']==1
    assert [x['state'] for x in mixed.json()['results']]==['conflict','confirmed']
    from app.models import V3MilkCollection
    with SessionLocal() as db:
        assert db.query(V3MilkCollection).count()==2
        assert str(db.query(V3MilkCollection).filter_by(farmer_id=ids[0]).one().quantity_litres)=='8.500'
