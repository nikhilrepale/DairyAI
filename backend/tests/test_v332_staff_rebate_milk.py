"""API integration checks: independent payroll, audited bonus, one-click milk receipt."""
import os
from datetime import date
from decimal import Decimal
from uuid import uuid4
from cryptography.fernet import Fernet
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import (Customer, Dairy, DairyMembership, User, DairyCenter, CenterFarmer,
                        V3MilkCollection, V3MilkQualityTest, V3MilkValuation, MilkRateChart,
                        MilkBonusV3Allocation, DairyBroadcastRecipient, SalaryLine)
from app.security import create_access_token
from app.services.banking import encrypt_details, validate_details

@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv('JWT_SECRET_KEY','test-secret-key-at-least-32-characters-long-123')
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    make_session=sessionmaker(bind=engine)
    db=make_session()
    dairy=Dairy(dairy_code='DC1',name='Mauli Dairy',active=True)
    owner=User(name='Dairy Owner',email='owner-test@example.test',password_hash='fake',active=True)
    db.add_all([dairy,owner]);db.flush()
    db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER',active=True))
    farmer=Customer(dairy_id=dairy.id,code='101',name='Farmer/Worker',active=True)
    other=Customer(dairy_id=dairy.id,code='102',name='Other Farmer',active=True)
    db.add_all([farmer,other]);db.flush()
    center=DairyCenter(dairy_id=dairy.id,code='CC1',name='Main Center',active=True)
    db.add(center);db.flush()
    db.add(CenterFarmer(dairy_id=dairy.id,farmer_id=farmer.id,center_id=center.id))
    account=validate_details({'beneficiary_name':'Mauli Dairy','account_number':'0000123456789',
        'confirm_account_number':'0000123456789','ifsc':'ABCD0123456','payment_mode':'NEFT'})
    beneficiary=validate_details({'beneficiary_name':'Worker Beneficiary','account_number':'0000456789012',
        'confirm_account_number':'0000456789012','ifsc':'EFGH0123456','payment_mode':'NEFT'})
    dairy.bank_details_encrypted=encrypt_details(account)
    farmer.bank_details_encrypted=encrypt_details(beneficiary)
    db.commit()
    token=create_access_token(owner.id,dairy.id)
    def dependency():
        session=make_session()
        try:yield session
        finally:session.close()
    app.dependency_overrides[get_db]=dependency
    client=TestClient(app)
    yield client,{'Authorization':f'Bearer {token}'},make_session,farmer.id,owner.id,dairy.id
    app.dependency_overrides.clear()
    db.close();engine.dispose()


def test_employee_farmer_separate_salary_and_bank_excel(setup):
    c,auth,make,fid,uid,did=setup
    body={'employee_code':'W-1','full_name':'Farmer/Worker','role':'MILK_COLLECTOR',
          'phone':None,'farmer_id':fid,'monthly_salary':'15000.00','active':True}
    r=c.post('/api/v2/payroll/workers',json=body,headers=auth)
    assert r.status_code==201,r.text
    assert c.post('/api/v2/payroll/workers',json=body,headers=auth).status_code==409
    listing=c.get('/api/v2/payroll/workers',headers=auth).json()['workers'][0]
    assert listing['farmer_id']==fid and listing['bank']['configured']
    r=c.post('/api/v2/payroll/runs',json={'year':2025,'month':10},headers=auth)
    assert r.status_code==201,r.text
    run_id=r.json()['id']
    line=c.get(f'/api/v2/payroll/runs/{run_id}',headers=auth).json()['lines'][0]
    r=c.put(f"/api/v2/payroll/runs/{run_id}/lines/{line['id']}",headers=auth,
       json={'expected_version':1,'allowance':'500','deduction':'200','reason':'Worked overtime'})
    assert r.status_code==200,r.text
    assert r.json()['net']=='15300.00'
    assert c.put(f"/api/v2/payroll/runs/{run_id}/lines/{line['id']}",headers=auth,
        json={'expected_version':1,'allowance':0,'deduction':0,'reason':'Stale'}).status_code==409
    r=c.post(f'/api/v2/payroll/runs/{run_id}/finalize',json={'payment_date':'2025-11-01'},headers=auth)
    assert r.status_code==200,r.text
    assert c.post(f'/api/v2/payroll/runs/{run_id}/finalize',json={'payment_date':'2025-11-01'},headers=auth).status_code==409
    export=c.get(f'/api/v2/payroll/runs/{run_id}/bank.xlsx',headers=auth)
    assert export.status_code==200 and export.content[:2]==b'PK'
    from zipfile import ZipFile
    from io import BytesIO
    with ZipFile(BytesIO(export.content)) as z:
        data=z.read('xl/worksheets/sheet1.xml').decode()
        assert '0000456789012' in data and '15300.00' in data
        assert 'PAB_VENDOR' in data
    slip=c.get(f"/api/v2/payroll/runs/{run_id}/slips/{line['id']}",headers=auth)
    assert slip.status_code==200 and '15300.00' in slip.text
    # Payroll doesn't touch milk/settlement or add a farmer ledger record.
    from app.models import LedgerEntry
    with make() as db:
        assert db.query(LedgerEntry).filter_by(dairy_id=did,customer_id=fid).count()==0


def test_owner_manual_fat_snf_one_step_confirmation(setup):
    c,auth,make,fid,uid,did=setup
    with make() as db:
        db.add(MilkRateChart(dairy_id=did,version=1,name='Simple',milk_type='cow',
             chart_type='FIXED_RATE',status='ACTIVE',effective_from=date(2025,1,1),
             fixed_rate=Decimal('50'),match_policy='EXACT_MATCH',created_by=uid))
        db.commit()
    request={'roll':'101','quantity_litres':'8.500','fat':'3.500','snf':'8.500',
             'collection_date':'2025-10-12','shift':'morning','submission_mode':'REVIEW','payload_schema_version':2,'client_request_id':str(uuid4())}
    r=c.post('/api/v3/owner/workflow/manual',json=request,headers=auth)
    assert r.status_code==201,r.text
    assert c.post('/api/v3/owner/workflow/manual',json=request,headers=auth).json()['created'] is False
    record_id=r.json()['id']
    r=c.get('/api/v3/owner/workflow/register?stage=READY&collection_date=2025-10-12&shift=morning',headers=auth)
    assert r.status_code==200,r.text
    assert r.json()['rows'][0]['fat']=='3.500'
    version=r.json()['rows'][0]['version']
    r=c.post(f'/api/v3/owner/workflow/collections/{record_id}/confirm-send',headers=auth,
      json={'expected_version':version,'quantity_litres':'8.500','fat':'3.500','snf':'8.500'})
    assert r.status_code==200,r.text
    assert r.json()['stage']=='SENT'
    assert r.json()['amount']=='425.00'
    with make() as db:
        from app.models import V3Notification
        assert db.query(V3Notification).filter_by(collection_id=record_id,dairy_id=did).count()==1
    assert c.post(f'/api/v3/owner/workflow/collections/{record_id}/confirm-send',headers=auth,
      json={'expected_version':1,'quantity_litres':'8.500','fat':'3.500','snf':'8.500'}).status_code==409


def test_yearly_v3_rebate_draft_edit_dispatch_once(setup):
    c,auth,make,fid,uid,did=setup
    with make() as db:
        chart=MilkRateChart(dairy_id=did,version=1,name='Fixed',milk_type='cow',chart_type='FIXED_RATE',
            status='ACTIVE',effective_from=date(2025,1,1),fixed_rate=50,created_by=uid)
        db.add(chart);db.flush()
        col=V3MilkCollection(dairy_id=did,farmer_id=fid,collector_id=uid,
             collection_date=date(2025,6,12),shift='morning',milk_type='cow',quantity_litres=10,
             client_request_id=str(uuid4()),state='PRICED',delivery_state='SENT')
        db.add(col);db.flush()
        quality=V3MilkQualityTest(dairy_id=did,collection_id=col.id,fat=3.5,snf=8.5,tested_by=uid)
        db.add(quality);db.flush()
        db.add(V3MilkValuation(dairy_id=did,collection_id=col.id,quality_test_id=quality.id,
            rate_chart_id=chart.id,rate_per_litre=50,amount=500))
        db.commit();collection_id=col.id
    data={'farmer_id':fid,'kind':'YEAR_END','description':'Annual award','period_start':'2025-01-01',
        'period_end':'2025-12-31','payout_start':'2026-10-01','payout_end':'2026-10-10',
        'per_litre':'1.50'}
    r=c.post('/api/v2/bonus/preview',json=data,headers=auth)
    assert r.status_code==200,r.text
    assert Decimal(r.json()['eligible_litres'])==10
    r=c.post('/api/v2/bonus/draft',json=data,headers=auth)
    assert r.status_code==201,r.text
    aid=r.json()['id']
    data['per_litre']='2.50'
    r=c.put(f'/api/v2/bonus/draft/{aid}',json=data,headers=auth)
    assert r.status_code==200,r.text
    assert r.json()['amount']=='25.00'
    r=c.post(f'/api/v2/bonus/{aid}/approve',json={},headers=auth)
    assert r.status_code==200,r.text
    assert r.json()['amount']=='25.00'
    with make() as db:
        assert db.query(MilkBonusV3Allocation).filter_by(collection_id=collection_id).count()==1
        assert db.query(DairyBroadcastRecipient).filter_by(farmer_id=fid).count()==1
    assert c.post('/api/v2/bonus/preview',json=data,headers=auth).json()['eligible_rows']==0
    assert c.put(f'/api/v2/bonus/draft/{aid}',json=data,headers=auth).status_code==409
