"""Focused tests with current authentication policy and synthetic data only."""
import sys
from datetime import date, timedelta
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def env(tmp_path,monkeypatch):
    pg = __import__('os').environ.get('DAIRYAI_CI_POSTGRES_URL')
    if pg:
        from urllib.parse import urlsplit
        parsed = urlsplit(pg)
        if (parsed.scheme != 'postgresql+psycopg' or parsed.hostname != '127.0.0.1'
                or parsed.path != '/dairyai_ci' or parsed.username != 'dairyai_ci' or parsed.query or parsed.fragment
                or __import__('os').environ.get('DAIRYAI_CI_ISOLATED') != '1'
                or __import__('os').environ.get('DAIRYAI_CI_POSTGRES') != '1'):
            pytest.fail('Refusing to reset any database other than isolated loopback dairyai_ci')
    monkeypatch.setenv('DATABASE_URL',pg or f'sqlite:///{tmp_path/"production429.db"}')
    monkeypatch.setenv('JWT_SECRET_KEY','test429-'+'x'*64)
    monkeypatch.setenv('REPORT_OUTPUT_KEY',Fernet.generate_key().decode())
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    monkeypatch.setenv('REPORT_WORKER_ENABLED','0')
    monkeypatch.setenv('DAIRYAI_ENV','test')
    monkeypatch.setenv('MILK_SYNC_BURST','100')
    for name in list(sys.modules):
        if name=='app' or name.startswith('app.'):del sys.modules[name]
    from app.database import Base,engine,SessionLocal
    from app.models import Dairy,User,DairyMembership,Customer,DairyCenter,CenterFarmer,CenterCollector,BillingPeriod,CustomerBill,V3FarmerLogin
    from app.security import create_access_token
    from app.main import app
    from fastapi.testclient import TestClient
    from decimal import Decimal
    if pg:
        from sqlalchemy import inspect, text
        with engine.begin() as conn:
            assert conn.execute(text('SELECT current_database()')).scalar_one() == 'dairyai_ci'
            assert conn.execute(text('SELECT current_user')).scalar_one() == 'dairyai_ci'
            assert conn.execute(text('SELECT count(*) FROM alembic_version')).scalar_one() == 1
            tables = [t for t in inspect(conn).get_table_names() if t != 'alembic_version']
            assert 'v3_milk_collections' in tables
            quoted = ','.join(conn.dialect.identifier_preparer.quote(t) for t in tables)
            conn.execute(text('TRUNCATE TABLE ' + quoted + ' RESTART IDENTITY CASCADE'))
    else:
        Base.metadata.create_all(engine)
    with SessionLocal() as db:
        d1=Dairy(name='Synthetic',dairy_code='T429');d2=Dairy(name='Other',dairy_code='X429')
        db.add_all([d1,d2]);db.flush()
        center=DairyCenter(dairy_id=d1.id,code='C1',name='Center');db.add(center);db.flush()
        tokens={}
        for role,d in [('COLLECTOR',d1),('OWNER',d1),('FARMER',d1),('OWNER2',d2),('COLLECTOR2',d1)]:
            actual=role.rstrip('2')
            u=User(name=role,email=role+'@example.invalid',password_hash='fixture-hash-'+role,account_kind=actual)
            db.add(u);db.flush()
            db.add(DairyMembership(dairy_id=d.id,user_id=u.id,role=actual))
            if actual=='COLLECTOR':db.add(CenterCollector(dairy_id=d.id,user_id=u.id,center_id=center.id))
            if role=='FARMER':farmer_user=u.id
            if role=='OWNER':owner_id=u.id
            tokens[role]={'Authorization':'Bearer '+create_access_token(u.id,d.id,password_hash=u.password_hash)}
        farmers=[Customer(dairy_id=d1.id,center_id=center.id,code=str(n),name=f'Farmer {n}') for n in range(1,21)]
        foreign=Customer(dairy_id=d2.id,code='1',name='Other Farmer')
        db.add_all([*farmers,foreign]);db.flush()
        db.add_all([CenterFarmer(dairy_id=d1.id,center_id=center.id,farmer_id=f.id) for f in farmers])
        db.add(V3FarmerLogin(dairy_id=d1.id,user_id=farmer_user,farmer_id=farmers[0].id))
        start=date.today()-timedelta(days=20)
        term=BillingPeriod(dairy_id=d1.id,start_date=start,end_date=start+timedelta(days=9),status='FINALIZED')
        db.add(term);db.flush()
        db.add(CustomerBill(dairy_id=d1.id,customer_id=farmers[0].id,period_id=term.id,created_by=owner_id,
            milk_amount=Decimal('400'),feed_amount=Decimal('0'),advance_principal=Decimal('0'),
            advance_interest=Decimal('0'),anamat_amount=Decimal('0'),payable=Decimal('400'),
            snapshot={'name':'Farmer 1','code':'1','has_activity':True,'milk_amount':'400','payable':'400'}))
        ids=[f.id for f in farmers];foreign_id=foreign.id;term_id=term.id;cid=center.id;db.commit()
    with TestClient(app) as client:
        yield client,tokens,ids,foreign_id,term_id,cid,SessionLocal,engine
    engine.dispose()


def configure_test_rates(session, farmer_id):
    """Synthetic explicit purchase charts for tests exercising priced owner input."""
    from app.models import Customer, User, MilkRateChart
    from decimal import Decimal
    with session() as db:
        did = db.get(Customer, farmer_id).dairy_id
        uid = db.query(User.id).filter_by(email='OWNER@example.invalid').scalar()
        for version, milk_type in enumerate(('cow', 'buffalo'), 1):
            db.add(MilkRateChart(dairy_id=did, version=version, name='Fixture '+milk_type,
                milk_type=milk_type, chart_type='FIXED_RATE', status='ACTIVE',
                effective_from=date.today()-timedelta(days=60), fixed_rate=Decimal('40'), created_by=uid))
        db.commit()


def item(farmer,**fields):
    return {'client_request_id':str(uuid4()),'farmer_id':farmer,'collection_date':date.today().isoformat(),
            'shift':'morning','milk_type':'cow','quantity_litres':'8.500','operation':'CREATE',**fields}


def test_batch_partial_replay_after_correction_and_tenant_isolation(env):
    client,tokens,ids,foreign,_,_,session,_=env
    url='/api/v3/collector/collections/batch?include_dispositions=true'
    first=item(ids[0]);entries=[first,item(ids[1]),item(foreign)]
    response=client.post(url,headers=tokens['COLLECTOR'],json={'entries':entries})
    assert response.status_code==200,response.text
    r=response.json()
    assert r['confirmed']==2 and r['needs_review']==1
    assert r['dispositions']=={'inserted':2,'corrected':0,'replayed':0}
    rec=r['results'][0]['record']
    correction=item(ids[0],operation='CORRECT',collection_id=rec['id'],expected_version=1,quantity_litres='7.250')
    corrected=client.post(url,headers=tokens['COLLECTOR'],json={'entries':[correction]}).json()
    assert corrected['confirmed']==1,corrected
    # Lost correction response: original exact result, no repeated notification.
    replayed_correction=client.post(url,headers=tokens['COLLECTOR'],json={'entries':[correction]}).json()
    assert corrected['results'][0]['disposition']=='corrected'
    assert replayed_correction['results'][0]['disposition']=='replayed'
    assert replayed_correction['results'][0]['record']==corrected['results'][0]['record']
    assert replayed_correction['confirmed']==corrected['confirmed']==1
    stale=item(ids[0],operation='CORRECT',collection_id=rec['id'],expected_version=1,quantity_litres='9')
    assert client.post(url,headers=tokens['COLLECTOR'],json={'entries':[stale]}).json()['needs_review']==1
    # Create replay after a later correction returns current record, not a write.
    replay=client.post(url,headers=tokens['COLLECTOR'],json={'entries':[first]}).json()
    assert replay['confirmed']==1 and replay['results'][0]['record']['litres']=='7.250'
    assert replay['dispositions']['replayed']==1
    assert client.post(url,headers=tokens['COLLECTOR2'],json={'entries':[first]}).json()['needs_review']==1
    assert client.post(url,headers=tokens['OWNER2'],json={'entries':[first]}).status_code==403
    from app.models import V3MilkCollection,V3Notification,MilkSyncReceipt
    with session() as db:
        assert db.query(V3MilkCollection).count()==2
        assert db.query(V3Notification).count()==0
        assert {r.delivery_state for r in db.query(V3MilkCollection)}=={"CHECK"}
        assert db.query(MilkSyncReceipt).count()==1
        assert db.get(V3MilkCollection,rec['id']).version==2


def test_create_selects_do_not_scale_with_batch_size_and_health_no_sql(env):
    client,tokens,ids,_,_,_,_,engine=env
    from sqlalchemy import event
    selects=[]
    def read(_conn,_cursor,stmt,*_args):
        if stmt.lstrip().upper().startswith('SELECT'):selects.append(stmt)
    event.listen(engine,'before_cursor_execute',read)
    try:
        assert client.get('/healthz').json()['status']=='ok'
        assert not selects
        r=client.post('/api/v3/collector/collections/batch',headers=tokens['COLLECTOR'],
                      json={'entries':[item(ids[0])]})
        assert r.json()['confirmed']==1,r.text
        one=len(selects);selects.clear()
        r=client.post('/api/v3/collector/collections/batch',headers=tokens['COLLECTOR'],
                      json={'entries':[item(i) for i in ids[1:16]]})
        assert r.json()['confirmed']==15,r.text
        print(f"Collector SELECT count 1 row={one}; 15 rows={len(selects)}")
        assert len(selects)<=one+2,(one,len(selects))
    finally:event.remove(engine,'before_cursor_execute',read)


def test_owner_batch_and_overload(env):
    client,tokens,ids,_,_,center,session,_=env
    from app.models import V3MilkCollection
    url='/api/v3/owner/workflow/manual/batch'
    configure_test_rates(session, ids[0])
    a={'client_request_id':str(uuid4()),'roll':'1','center_id':center,'expected_farmer_id':ids[0],
       'collection_date':date.today().isoformat(),'shift':'evening','quantity_litres':'8.000','fat':'3.5','snf':'8.5','submission_mode':'REVIEW','payload_schema_version':2}
    b={**a,'client_request_id':str(uuid4()),'expected_farmer_id':ids[1]}
    r=client.post(url,headers=tokens['OWNER'],json={'entries':[a,b]})
    assert r.status_code==200 and r.json()['confirmed']==1,r.text
    again=client.post(url,headers=tokens['OWNER'],json={'entries':[a]})
    assert again.json()['confirmed']==1
    with session() as db:assert db.query(V3MilkCollection).count()==1
    from app.services.admission import sync_rate_limit
    import app.services.admission as admission
    from fastapi import HTTPException
    import os
    before=os.environ['MILK_SYNC_BURST']
    os.environ['MILK_SYNC_BURST']='2'
    try:
        sync_rate_limit(999,999);sync_rate_limit(999,999)
        with pytest.raises(HTTPException) as e:sync_rate_limit(999,999)
        assert e.value.status_code==429 and 'Retry-After' in e.value.headers
    finally:os.environ['MILK_SYNC_BURST']=before


def test_report_durable_job_is_scoped_encrypted_and_reuses_id(env):
    client,tokens,ids,foreign,term,_,session,_=env
    from app.routes.report_jobs import process_one,report_slot
    from app.models import ReportJob
    url='/api/v3/report-jobs'
    body={'request_id':str(uuid4()),'kind':'OWNER_BILLS','period_id':term}
    queued=client.post(url,headers=tokens['OWNER'],json=body)
    assert queued.status_code==202,queued.text
    job=queued.json()['id']
    assert client.post(url,headers=tokens['OWNER'],json=body).json()['id']==job
    assert client.get(url+'/'+job,headers=tokens['OWNER2']).status_code==404
    assert client.post(url,headers=tokens['FARMER'],json=body).status_code==403
    assert report_slot.acquire(False)
    try:
        assert not process_one()
        assert client.get(f'/api/v2/billing/{term}/bills.pdf',headers=tokens['OWNER']).status_code==503
    finally: report_slot.release()
    assert process_one()
    status=client.get(url+'/'+job,headers=tokens['OWNER']).json()
    assert status['status']=='COMPLETED',status
    file=client.get(url+'/'+job+'/file',headers=tokens['OWNER'])
    assert file.status_code==200 and file.content.startswith(b'%PDF-')
    assert client.get(url+'/'+job+'/file',headers=tokens['OWNER2']).status_code==404
    with session() as db:
        stored=db.get(ReportJob,job)
        assert not stored.output.startswith(b'%PDF-')
        assert stored.status=='COMPLETED'


def test_report_failure_retry_and_restart_claim(env):
    client,tokens,_,_,term,_,session,_=env
    from app.routes.report_jobs import process_one,claim_job,now
    from app.models import ReportJob
    url='/api/v3/report-jobs'
    body={'request_id':str(uuid4()),'kind':'SETTLEMENT','period_id':term}
    j=client.post(url,headers=tokens['OWNER'],json=body).json()['id']
    claimed=claim_job();assert claimed[0]==j
    assert not process_one()
    with session() as db:
        db.get(ReportJob,j).started_at=now()-timedelta(minutes=16);db.commit()
    assert process_one()
    assert client.get(url+'/'+j,headers=tokens['OWNER']).json()['status']=='COMPLETED'
    bad=client.post(url,headers=tokens['OWNER'],json={**body,'request_id':str(uuid4()),'period_id':99999}).json()['id']
    assert process_one()
    assert client.get(url+'/'+bad,headers=tokens['OWNER']).json()['status']=='FAILED'
    assert client.post(url+'/'+bad+'/retry',headers=tokens['OWNER']).json()['status']=='PENDING'


def test_bank_job_export_audit_and_file_are_atomic(env,monkeypatch):
    client,tokens,ids,_,term,_,session,_=env
    from app.models import Dairy,Customer,BankPaymentExport
    from app.services.banking import encrypt_details
    import app.routes.report_jobs as reports
    with session() as db:
        d=db.query(Dairy).filter_by(dairy_code='T429').one()
        d.bank_details_encrypted=encrypt_details({'account_number':'001234567890',
            'beneficiary_name':'Synthetic Dairy','ifsc':'ICIC0001234'})
        db.get(Customer,ids[0]).bank_details_encrypted=encrypt_details({
            'account_number':'001234567891','beneficiary_name':'Synthetic Farmer','ifsc':'ICIC0001234'})
        db.commit()
    url='/api/v3/report-jobs'
    body={'request_id':str(uuid4()),'kind':'BANK_EXPORT','period_id':term,
          'payment_date':date.today().isoformat(),'subscription_expected':'0.00'}
    job=client.post(url,headers=tokens['OWNER'],json=body).json()['id']
    assert reports.process_one()
    assert client.get(url+'/'+job+'/file',headers=tokens['OWNER']).content.startswith(b'PK')
    assert client.post(url,headers=tokens['OWNER'],json=body).json()['id']==job
    assert not reports.process_one()
    with session() as db:assert db.query(BankPaymentExport).count()==1
    # Force failure after the existing export builder has created audit rows.
    monkeypatch.setattr(reports,'MAX_FILE_BYTES',1)
    failed=client.post(url,headers=tokens['OWNER'],json={**body,'request_id':str(uuid4())}).json()['id']
    assert reports.process_one()
    assert client.get(url+'/'+failed,headers=tokens['OWNER']).json()['status']=='FAILED'
    with session() as db:assert db.query(BankPaymentExport).count()==1
