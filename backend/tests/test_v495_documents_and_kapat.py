"""v495 financial regression: open-term overrides, exact funded distribution, PDFs."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
from fastapi import HTTPException
import pytest

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base,get_db
from app.main import app
from app.security import create_access_token
from app.services.banking import encrypt_details,validate_details
from app.models import (Dairy,User,Customer,DairyMembership,DairyCenter,CenterFarmer,
    V3MilkCollection,V3MilkQualityTest,DairyBakshisRule,FarmerBakshisRule,DairyFinancialPolicy)
from app.services.bakshis import quote
from app.models import (FarmerMasterProfile, DairyKapatVersion, FarmerAnamatRule,
    V3MilkValuation, MilkRateChart, BillingPeriod, CustomerBill, MilkBonusAward,
    MilkBonusV3Allocation, Advance, AnamatEntry)
from app.services.kapat import KapatSpec
from app.services.farmer_term_kapat import TermChanges, refresh_auto_bonus, save_term_changes, open_day
from app.services.anamat_rules import schedule_anamat
from app.services.settlements import SettlementService
from app.routes.experience import (DateRange, finalize_billing, combined_distribution,
    save_combined_distribution, CombinedCreditBatch, CombinedCreditRow,
    download_finalized_bills_pdf, draft_settlement_excel)
from app.routes.report_jobs import ReportIn

Decimal=D

START, END = date(2026, 11, 21), date(2026, 11, 30)

@pytest.fixture()
def fx():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy=Dairy(name='चाचणी डेअरी',dairy_code='BILL381')
        owner=User(name='Owner',email='billing381@test.invalid',password_hash='x')
        db.add_all([dairy,owner]);db.flush()
        farmer=Customer(dairy_id=dairy.id,code='3',name='सारिका पाटील',payout_method='CASH')
        db.add(farmer);db.flush()
        db.add(MilkRateChart(dairy_id=dairy.id,version=1,name='Test rate',milk_type='cow',
            chart_type='FIXED_RATE',effective_from=date(2026,1,1),created_by=owner.id))
        db.flush()
        ctx=SimpleNamespace(dairy=dairy,user=owner)
        yield db, ctx, farmer
    engine.dispose()

def v3(db,ctx,farmer,day=START,shift='morning',state='PRICED',delivery='SENT',litres='10.000'):
    row=V3MilkCollection(dairy_id=ctx.dairy.id,farmer_id=farmer.id,collector_id=ctx.user.id,
        collection_date=day,shift=shift,milk_type='cow',quantity_litres=Decimal(litres),
        client_request_id=f'{day.isoformat()}-{shift}-{farmer.id}',
        state=state,delivery_state=delivery)
    db.add(row);db.flush()
    if state=='PRICED':
        quality=V3MilkQualityTest(dairy_id=ctx.dairy.id,collection_id=row.id,
            fat=Decimal('3.5'),snf=Decimal('8.5'),tested_by=ctx.user.id)
        db.add(quality);db.flush()
        db.add(V3MilkValuation(dairy_id=ctx.dairy.id,collection_id=row.id,
            quality_test_id=quality.id,rate_chart_id=1,
            rate_per_litre=Decimal('41'),amount=Decimal(litres)*Decimal('41')))
        db.flush()
    return row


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


def rules(db,ctx,f):
    db.add_all([DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=START,per_litre=D('1.50'),chart_basis='BASE'),
        FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=f.id,effective_from=START,mode='DEFERRED'),
        DairyFinancialPolicy(dairy_id=ctx.dairy.id,version=1,effective_from=START,anamat_enabled=True,
                            anamat_rate=D('2'),created_by=ctx.user.id)])
    db.flush()


def valued(db,ctx,f,day=START,shift='morning',litres='10'):
    db.query(MilkRateChart).filter_by(dairy_id=ctx.dairy.id).one().fixed_rate=D('42')
    row=v3(db,ctx,f,day=day,shift=shift,litres=litres)
    val=db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
    val.rate_per_litre,val.amount,meta=quote(db,row,D('42'),D(litres))
    for key,value in meta.items():setattr(val,key,value)
    db.flush()
    return row,val


def test_current_automatic_bonus_and_editable_annual_installment(fx,monkeypatch):
    db,ctx,f=fx;ctx.membership=SimpleNamespace(role='OWNER')
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date(2026,11,24))
    db.add(DairyKapatVersion(dairy_id=ctx.dairy.id,effective_from=START,
        definition=KapatSpec(enabled=['anamat','bonus','advance','interest'],bonus_rate='1.5',interest_rate=12).model_dump(mode='json'),
        approved_by=ctx.user.id,approval_note='test approval'))
    profile=FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=f.id,milk_category='COW1',bachat_per_litre=0)
    db.add(profile);db.flush()
    row,val=valued(db,ctx,f)
    rowid=row.id
    assert val.rate_per_litre==D('43.5') and val.bakshis_withheld==0
    db.add(Advance(dairy_id=ctx.dairy.id,customer_id=f.id,principal=1000,outstanding=1000,
        installment=100,term_interest_rate=5,advance_date=START,created_by=ctx.user.id))
    db.flush()
    day=open_day(db,ctx.dairy.id)
    schedule_anamat(db,ctx,f.id,profile,D(2),current_term=True,force=True,explicit_open_day=day)
    profile.bachat_per_litre=D(2);db.flush()
    save_term_changes(db,ctx,f.id,TermChanges(annual_interest_rate=D(12),installment_total=D(20)),day)
    refresh_auto_bonus(db,ctx,f.id,day);db.commit()
    assert val.bakshis_withheld==D(15)
    assert row.id==rowid and row.delivery_state=='SENT'
    b=SettlementService(db,ctx.dairy.id).term_preview(START,END)['bills'][0]
    assert D(b['advance_principal'])==20 and D(b['advance_interest'])==D('3.29')
    assert D(b['anamat_amount'])==20
    assert draft_settlement_excel(ctx,START,END,db).body.startswith(b'PK')

def test_exact_combined_distribution_once_and_frozen_bill(fx,monkeypatch):
    db,ctx,f=fx
    rules(db,ctx,f)
    row,val=valued(db,ctx,f);db.commit()
    closed=finalize_billing(DateRange(start=START,end=END),ctx,db)
    frozen=db.query(CustomerBill).filter_by(period_id=closed['period_id']).one().snapshot.copy()
    start,end=date(2026,12,1),date(2026,12,10)
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date(2026,12,10))
    data=combined_distribution(start,end,START,END,ctx,db)
    r=data['rows'][0]
    assert D(r['anamat'])==20 and D(r['bakshis'])==15 and D(r['eligible_litres'])==10
    body=CombinedCreditBatch(start=start,end=end,source_start=START,source_end=END,
        rows=[CombinedCreditRow(farmer_id=f.id,anamat=20,bakshis=15)])
    save_combined_distribution(body,ctx,db)
    b=SettlementService(db,ctx.dairy.id).term_preview(start,end)['bills'][0]
    assert D(b['anamat_distribution'])==20 and D(b['bakshis_exact'])==15
    result=finalize_billing(DateRange(start=start,end=end),ctx,db)
    assert db.query(MilkBonusV3Allocation).count()==1
    assert db.query(MilkBonusAward).one().amount_snapshot==15
    assert db.query(CustomerBill).filter_by(period_id=closed['period_id']).one().snapshot==frozen
    pdf=download_finalized_bills_pdf(result['period_id'],ctx,None,db,customer_ids=str(f.id))
    assert pdf.body.startswith(b'%PDF')
    with pytest.raises(HTTPException):download_finalized_bills_pdf(result['period_id'],ctx,None,db,customer_ids='99999')
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date(2026,12,21))
    assert combined_distribution(date(2026,12,21),date(2026,12,31),START,END,ctx,db)['rows']==[]

def test_payroll_pdf_and_repeat_export(setup):
    c,auth,make,fid,uid,did=setup
    assert c.post('/api/v2/payroll/workers',json={'full_name':'कर्मचारी पाटील','farmer_id':fid,'monthly_salary':12000},headers=auth).status_code==201
    run=c.post('/api/v2/payroll/runs',json={'year':2025,'month':10},headers=auth).json()['id']
    url=f'/api/v2/payroll/runs/{run}'
    assert c.get(url+'/slips.pdf',headers=auth).status_code==409
    assert c.get(url+'/bank.xlsx',headers=auth).status_code==409
    assert c.post(url+'/finalize',json={'payment_date':'2025-11-01'},headers=auth).status_code==200
    detail=c.get(url,headers=auth).json()
    assert not detail['exported_before']
    line=detail['lines'][0]['id']
    assert c.get(url+'/slips.pdf',params={'line_ids':line},headers=auth).content.startswith(b'%PDF')
    assert c.get(url+'/slips.pdf',params={'line_ids':9999},headers=auth).status_code==404
    assert c.get(url+'/bank.xlsx',headers=auth).content.startswith(b'PK')
    assert c.get(url,headers=auth).json()['exported_before']
    assert c.get(url+'/slips.pdf').status_code in (401,403)

def test_owner_api_updates_existing_current_term_and_creates_new_profile(setup,monkeypatch):
    c,auth,make,fid,uid,did=setup
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date(2026,11,24))
    with make() as db:
        db.add(DairyKapatVersion(dairy_id=did,effective_from=START,
            definition=KapatSpec(enabled=['anamat','bonus','advance','interest','quantity','difference'],bonus_rate='1.5',interest_rate=12).model_dump(mode='json'),
            approved_by=uid,approval_note='test approval'))
        db.add(FarmerMasterProfile(dairy_id=did,farmer_id=fid,milk_category='COW1',bachat_per_litre=0))
        db.commit()
    data=c.get(f'/api/v2/rules/farmers/{fid}',headers=auth)
    assert data.status_code==200,data.text
    assert data.json()['term_kapat']['dairy_interest']['rate']=='12'
    payload={'expected_version':1,'name':'Farmer/Worker','phone':'','milk_category':'COW1',
        'bachat_per_litre':'2','current_term_kapat':True,'anamat_override_changed':True,'anamat_apply_current_term':True,
        'term_changes':{'annual_interest_rate':'9','installment_total':'30'},
        'ghasara':{'enabled':True,'base_litres':100,'deduction_litres':1},'difference':{'per_litre':'0.25'}}
    r=c.put(f'/api/v3/owner/farmers/{fid}/complete',json=payload,headers=auth)
    assert r.status_code==200,r.text
    detail=c.get(f'/api/v2/rules/farmers/{fid}',headers=auth).json()
    assert D(detail['farmer_current_anamat_rate'])==2
    assert D(detail['term_kapat']['annual_interest_rate'])==9
    assert D(detail['term_kapat']['difference'])==D('0.25')
    assert D(detail['term_kapat']['ghasara']['deduction_litres'])==1
    r=c.post('/api/v3/owner/farmers',json={'name':'New Farmer','phone':'','center_id':1,'payout_method':'CASH',
        'milk_category':'COW1','bachat_per_litre':'1','current_term_kapat':True,
        'term_changes':{'annual_interest_rate':'10'}},headers=auth)
    assert r.status_code==201,r.text
    new=c.get(f"/api/v2/rules/farmers/{r.json()['id']}",headers=auth).json()
    assert D(new['farmer_current_anamat_rate'])==1 and D(new['term_kapat']['annual_interest_rate'])==10

def test_admin_workbook_adds_only_missing_bank_on_exact_existing_match(setup):
    import hashlib
    from app.services.farmer_import import run_import
    from app.services.banking import decrypt_details
    c,auth,make,fid,uid,did=setup
    with make() as db:
        customer=db.get(Customer,fid);customer.center_id=1;customer.bank_details_encrypted=None;db.commit()
        ctx=SimpleNamespace(dairy=db.get(Dairy,did),user=db.get(User,uid))
        payload=b'center,code,name,beneficiaryname,accountnumber,ifsc\nA,101,Farmer/Worker,Farmer Worker,000012340000,ABCD0123456\n'
        digest=hashlib.sha256(payload).hexdigest()
        options={'mapping':{'A':{'id':1}},'overrides':{},'skip_blank':True,'include_bank':True}
        assert run_import(db,ctx,payload,'a.csv',**options)['counts']['bank_update']==1
        result=run_import(db,ctx,payload,'a.csv',commit=True,expected_digest=digest,**options)
        assert result['bank_updated']==1 and result['imported']==0
        assert decrypt_details(db.get(Customer,fid).bank_details_encrypted)['account_number']=='000012340000'
        changed=payload.replace(b'000012340000',b'000012349999')
        second=run_import(db,ctx,changed,'a.csv',**options)
        assert second['counts']['existing']==1
