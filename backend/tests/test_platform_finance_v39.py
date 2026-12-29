"""Fictional, isolated tests for exact-rupee allocation, platform auth and no duplicate fees."""
import os
import sys
from datetime import date,timedelta,datetime,timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet


@pytest.fixture
def scenario(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_URL','sqlite:///'+str(tmp_path/'finance.db'))
    monkeypatch.setenv('JWT_SECRET_KEY','unit-test-platform-long-secret-'+'a'*48)
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    for m in list(sys.modules):
        if m=='app' or m.startswith('app.'):
            del sys.modules[m]
    from app.database import Base,engine
    import app.models
    Base.metadata.create_all(engine)
    from app.main import app
    from fastapi.testclient import TestClient
    with TestClient(app) as api:
        result=api.post('/api/auth/register',json={
            'dairy_name':'Synthetic Dairy','dairy_code':'SYNTV39','name':'Test Operator',
            'email':'operator@demo.invalid','password':'test-password-123456789','preferred_language':'mr'})
        assert result.status_code==201,result.text
        owner={'Authorization':'Bearer '+result.json()['access_token']}
        farmer=api.post('/api/customers',headers=owner,json={'code':'101','name':'Synthetic Farmer'}).json()['id']
        yield api,owner,farmer,result.json()['dairy']['id']
    engine.dispose()


def _account(name):
    return {'beneficiary_name':name,'account_number':'01234567890','confirm_account_number':'01234567890',
            'ifsc':'ABCD0123456','bank_name':'Test Bank','branch_name':'Test Branch',
            'payment_mode':'NEFT','account_type':'Savings'}


def _milk(api,owner,farmer,day,quantity='10.000'):
    chart=api.post('/api/rate-charts',headers=owner,json={'name':'Test only','milk_type':'cow',
       'chart_type':'FIXED_RATE','effective_from':str(day-timedelta(days=3)),'fixed_rate':'40.0000'})
    assert chart.status_code==201,chart.text
    activated=api.post('/api/rate-charts/'+str(chart.json()['id'])+'/activate',headers=owner)
    assert activated.status_code==200,activated.text
    result=api.post('/api/v2/milk/manual',headers=owner,json={'customer_id':farmer,'collection_date':str(day),
         'session':'morning','milk_type':'cow','quantity':quantity,'fat':'4.2','snf':'8.6'})
    assert result.status_code==201,result.text


def test_platform_token_does_not_work_as_dairy_token(scenario):
    api,owner,farmer,did=scenario
    from app.models import PlatformAdministrator,User
    from app.database import SessionLocal
    with SessionLocal() as db:
        user=db.query(User).filter_by(email='operator@demo.invalid').one()
        db.add(PlatformAdministrator(user_id=user.id,active=True));db.commit()
    assert api.get('/api/platform/dairies',headers=owner).status_code==401
    auth=api.post('/api/platform/login',json={'identifier':'operator@demo.invalid','password':'test-password-123456789'})
    assert auth.status_code==200,auth.text
    admin={'Authorization':'Bearer '+auth.json()['access_token']}
    assert api.get('/api/platform/dairies',headers=admin).status_code==200
    assert api.get('/api/customers',headers=admin).status_code==401
    cfg=api.put(f'/api/platform/dairies/{did}/pricing',headers=admin,json={
        'effective_from':str(date.today()+timedelta(days=10)),'farmer_term_fee':'3.00','owner_term_fee':'25.00'})
    assert cfg.status_code==200,cfg.text
    pending=api.get('/api/v2/finance/platform-fees/pending',headers=owner)
    assert pending.status_code==200,pending.text
    proposals=pending.json()['dairy_pricing']
    assert proposals and proposals[0]['id']==cfg.json()['id']
    approved=api.post('/api/v2/finance/platform-fees/accept',headers=owner,json={
        'pricing_ids':[cfg.json()['id']],'farmer_override_ids':[],
        'acknowledge':'I_ACCEPT_PLATFORM_FEES','farmer_authorization_confirmed':True})
    assert approved.status_code==200,approved.text
    assert api.post('/api/v2/finance/platform-fees/accept',headers=owner,json={
        'pricing_ids':[cfg.json()['id']],'farmer_override_ids':[],
        'acknowledge':'I_ACCEPT_PLATFORM_FEES'}).status_code==409


def test_term_interest_fee_export_and_owner_subscription_reconcile(scenario):
    api,owner,farmer,did=scenario
    from app.models import PlatformDairyPricing,PlatformConfiguration,FarmerMilkDifference,User
    from app.services.banking import encrypt_details,validate_details
    from app.database import SessionLocal
    day=date.today()-timedelta(days=19)
    start,end=day-timedelta(days=1),day+timedelta(days=1)
    _milk(api,owner,farmer,day)
    with SessionLocal() as db:
        owner_user=db.query(User).filter_by(email='operator@demo.invalid').one()
        db.add(PlatformDairyPricing(dairy_id=did,effective_from=start,farmer_term_fee=Decimal('5'),
           owner_term_fee=Decimal('50'),created_by=owner_user.id,accepted_at=datetime.now(timezone.utc),accepted_by=owner_user.id))
        db.add(FarmerMilkDifference(dairy_id=did,customer_id=farmer,effective_from=start,
           per_litre=Decimal('1'),note='test differential',created_by=owner_user.id))
        db.add(PlatformConfiguration(id=1,bank_details_encrypted=encrypt_details(validate_details(_account('DairyAI Platform'))),
           updated_by=owner_user.id))
        db.commit()
    assert api.put('/api/v2/bank/dairy',headers=owner,json=_account('Dairy Debit')).status_code==200
    assert api.put(f'/api/v2/bank/customers/{farmer}',headers=owner,json=_account('Synthetic Farmer')).status_code==200
    advance=api.post('/api/v2/advances',headers=owner,json={'customer_id':farmer,'principal':'200',
        'installment':'50','term_interest_rate':'1.0000','advance_date':str(start)})
    assert advance.status_code==201,advance.text
    preview=api.get(f'/api/v2/billing/preview?start={start}&end={end}',headers=owner)
    assert preview.status_code==200,preview.text
    bill=next(b for b in preview.json()['bills'] if b['customer_id']==farmer)
    assert Decimal(bill['milk_amount'])==Decimal('400.00')
    assert Decimal(bill['difference_amount'])==Decimal('10.00')
    assert Decimal(bill['advance_interest'])==Decimal('2.00')
    assert Decimal(bill['platform_fee_collected'])==Decimal('5.00')
    assert Decimal(bill['payable'])==Decimal('353.00')
    assert Decimal(bill['payable'])+Decimal(bill['platform_fee_collected'])==Decimal('358.00')
    assert preview.json()['owner_subscription_due']=='50.00'
    finalized=api.post('/api/v2/billing/finalize',headers=owner,json={'start':str(start),'end':str(end)})
    assert finalized.status_code==200,finalized.text
    pid=finalized.json()['period_id']
    bank=api.get(f'/api/v2/bank/billing/{pid}/preview',headers=owner)
    assert bank.status_code==200,bank.text
    assert bank.json()['platform_fee_total']=='5.00'
    assert bank.json()['ready']==2
    assert bank.json()['missing']==[]
    assert Decimal(bank.json()['total'])==Decimal('358.00')
    exported=api.post(f'/api/v2/bank/billing/{pid}/export',headers=owner)
    assert exported.status_code==200,exported.text[:500] if exported.status_code!=200 else ''
    from zipfile import ZipFile
    from io import BytesIO
    with ZipFile(BytesIO(exported.content)) as xlsx:
        workbook='\n'.join(xlsx.read(name).decode('utf-8') for name in xlsx.namelist() if name.endswith('.xml'))
        assert 'DairyAI Platform' in workbook
        assert '353.00' in workbook
        assert '5.00' in workbook

    from app.models import PlatformFeeAllocation,PlatformSubscriptionInvoice
    with SessionLocal() as db:
        fees=db.query(PlatformFeeAllocation).filter_by(period_id=pid).all()
        invoice=db.query(PlatformSubscriptionInvoice).filter_by(period_id=pid).one()
        assert len(fees)==1 and fees[0].amount==Decimal('5.00')
        assert invoice.amount==Decimal('50.00')
    again=api.post('/api/v2/billing/finalize',headers=owner,json={'start':str(start),'end':str(end)})
    assert again.json()['already_finalized'] is True


def test_fee_cannot_exceed_farmer_payable(scenario):
    api,owner,farmer,did=scenario
    from app.models import PlatformDairyPricing,User
    from app.database import SessionLocal
    day=date.today()-timedelta(days=18)
    _milk(api,owner,farmer,day,quantity='1')
    with SessionLocal() as db:
        admin=db.query(User).filter_by(email='operator@demo.invalid').one()
        db.add(PlatformDairyPricing(dairy_id=did,effective_from=day,farmer_term_fee=Decimal('90.00'),
           owner_term_fee=0,created_by=admin.id,accepted_at=datetime.now(timezone.utc),accepted_by=admin.id));db.commit()
    data=api.get(f'/api/v2/billing/preview?start={day}&end={day}',headers=owner).json()
    bill=next(b for b in data['bills'] if b['customer_id']==farmer)
    assert bill['platform_fee_due']=='90.00'
    assert bill['platform_fee_collected']=='40.00'
    assert bill['platform_fee_uncollected']=='50.00'
    assert bill['payout']=='0.00'


def test_annual_rebate_one_per_year_and_one_term(scenario):
    api,owner,farmer,did=scenario
    year=date.today().year-1
    collection_day=date(year,12,10)
    start,end=date(year,12,21),date(year,12,31)
    # Legacy annual rebate covers only eligible deferred or historical
    # unclassified milk, never today's non-eligible (NONE/IMMEDIATE) entries.
    from app.database import SessionLocal
    from app.models import FarmerBakshisRule
    with SessionLocal() as db:
        db.add(FarmerBakshisRule(dairy_id=did,farmer_id=farmer,
                                effective_from=collection_day,mode='DEFERRED'))
        db.commit()
    _milk(api,owner,farmer,collection_day,quantity='10.000')
    draft=api.post(f'/api/v2/finance/farmers/{farmer}/annual-rebate',headers=owner,json={
        'year':year,'per_litre':'1.0000','payout_start':str(start),'payout_end':str(end)})
    assert draft.status_code==201,draft.text
    assert api.post(f'/api/v2/finance/farmers/{farmer}/annual-rebate',headers=owner,json={
        'year':year,'per_litre':'1.0000','payout_start':str(start),'payout_end':str(end)}).status_code==409
    approved=api.post(f'/api/v2/finance/annual-rebates/{draft.json()["id"]}/approve',headers=owner)
    assert approved.status_code==200,approved.text
    assert approved.json()['litres']=='10.000'
    assert approved.json()['amount']=='10.00'
    assert api.post(f'/api/v2/finance/annual-rebates/{draft.json()["id"]}/approve',headers=owner).status_code==409
    preview=api.get(f'/api/v2/billing/preview?start={start}&end={end}',headers=owner)
    assert preview.status_code==200,preview.text
    bill=next(x for x in preview.json()['bills'] if x['customer_id']==farmer)
    assert bill['annual_rebate']=='10.00'
    assert bill['payable']=='10.00'
    done=api.post('/api/v2/billing/finalize',headers=owner,json={'start':str(start),'end':str(end)})
    assert done.status_code==200,done.text
    from app.database import SessionLocal
    from app.models import LedgerEntry
    with SessionLocal() as db:
        bonuses=db.query(LedgerEntry).filter_by(dairy_id=did,customer_id=farmer,entry_type='annual_rebate_credit').all()
        assert len(bonuses)==1 and bonuses[0].amount==Decimal('10.00')
