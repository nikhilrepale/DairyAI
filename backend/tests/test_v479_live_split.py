from datetime import date,timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from io import BytesIO
from fastapi import HTTPException,Response
import pytest
from cryptography.fernet import Fernet
from openpyxl import load_workbook
from test_v381_billing_v3_reconciliation import fx,v3
from app.models import (Customer,CustomerBill,BillingPeriod,FarmerAnamatRule,DairyFinancialPolicy,
    Advance,AdvanceRepayment,AnamatEntry,V3Notification,V3OutboxEvent,V3MilkValuation,
    DairyBakshisRule,FarmerBakshisRule,DairyCenter,SettlementCreditDraft,MilkRateChart)
from app.routes.experience import finalize_billing,FinalizeBillingIn,DateRange,bill_preview,download_finalized_bills_pdf,download_settlement_excel
from app.routes.banking import payment_preview,download_bank_xlsx
from app.services.bank_account_import import import_accounts
from app.services.banking import encrypt_details,decrypt_details
from app.services.billing_segments import open_segment
from app.services.open_term_bakshis import apply_saved_bakshis
from app.services.milk_display import quality,milk_message
from app.services.settlements import SettlementService

START=date(2026,12,21);END=date(2026,12,23);REST=date(2026,12,24);LAST=date(2026,12,31)
def make_milk(db,ctx,f,day,rate='42'):
    db.query(MilkRateChart).filter_by(dairy_id=ctx.dairy.id).one().fixed_rate=D("42")
    c=v3(db,ctx,f,day=day)
    val=db.query(V3MilkValuation).filter_by(collection_id=c.id).one()
    val.rate_per_litre=D(rate);val.amount=D(rate)*D(10)
    return c
def bank(name,num):
    return encrypt_details({'beneficiary_name':name,'account_number':num,'ifsc':'SBIN0008947','payment_mode':'NEFT'})
def test_actual_split_correction_bills_and_payment(fx,monkeypatch):
    db,ctx,a=fx;now=[END]
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:now[0])
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    ctx.dairy.bank_details_encrypted=bank('Dairy','00123456789')
    a.payout_method='BANK';a.bank_details_encrypted=bank(a.name,'00111111111')
    b=Customer(dairy_id=ctx.dairy.id,name='Immediate farmer',code='4',payout_method='BANK',
        bank_details_encrypted=bank('Immediate farmer','00222222222'))
    db.add(b);db.flush()
    db.add_all([DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=REST,per_litre=D('1.5'),chart_basis='BASE'),
        FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=a.id,effective_from=REST,mode='DEFERRED'),
        FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=b.id,effective_from=REST,mode='IMMEDIATE'),
        FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=a.id,effective_from=START,per_litre=D('2')),
        DairyFinancialPolicy(dairy_id=ctx.dairy.id,created_by=ctx.user.id,version=1,effective_from=START,
            management_deduction=D('10')),
        Advance(dairy_id=ctx.dairy.id,customer_id=a.id,principal=D('1000'),outstanding=D('1000'),
            installment=D('100'),term_interest_rate=D('1.1'),advance_date=START,created_by=ctx.user.id)])
    for i in range(3):
        for f in (a,b):make_milk(db,ctx,f,START+timedelta(days=i))
    db.commit()
    result=apply_saved_bakshis(db,ctx,REST)
    assert D(result['increase'])==45
    assert db.query(V3Notification).count()==0
    apply_saved_bakshis(db,ctx,REST,result['digest'])
    assert db.query(V3Notification).count()==3
    assert all('43.50' in n.message for n in db.query(V3Notification).all())
    from app.routes.ecosystem import _correction_audits,_notice_correction
    for note in db.query(V3Notification).all():
        audits=_correction_audits(db,ctx.dairy.id,note.farmer_id,[note.collection_id])
        correction=_notice_correction(audits[note.collection_id],note.kind)
        assert D(correction['before']['rate'])==42 and D(correction['after']['rate'])==D('43.50')
    again=apply_saved_bakshis(db,ctx,REST)
    assert again['rows']==0
    p=bill_preview(ctx,START,END,db);assert not p['bank_issues']
    rows={r['customer_id']:r for r in p['bills']}
    assert D(rows[a.id]['anamat_amount'])==60 and D(rows[b.id]['milk_amount'])==1305
    assert D(rows[a.id]['advance_principal'])==0 and D(rows[a.id]['management_deduction'])==0
    assert D(rows[a.id]['advance_interest'])==3
    early=FinalizeBillingIn(start=START,end=END,early_close=True)
    first=finalize_billing(early,ctx,db);pid=first['period_id']
    assert finalize_billing(early,ctx,db)['already_finalized']
    assert db.query(CustomerBill).count()==2
    assert db.query(V3Notification).filter_by(kind='BILL_FINALIZED').count()==2
    assert db.query(V3OutboxEvent).count()==5
    assert db.query(AnamatEntry).count()==1
    assert open_segment(db,ctx.dairy.id,END)==(REST,LAST)
    assert download_finalized_bills_pdf(pid,ctx,None,db).body.startswith(b'%PDF')
    xl=download_settlement_excel(pid,ctx,db)
    assert load_workbook(BytesIO(xl.body)).active.max_row==3
    pay=payment_preview(pid,ctx,Response(),END,db)
    assert pay['can_export']
    x=download_bank_xlsx(pid,ctx,END,None,db)
    assert load_workbook(BytesIO(x.body)).active.max_row==3
    now[0]=LAST
    for i in range(8):
        make_milk(db,ctx,a,REST+timedelta(days=i));make_milk(db,ctx,b,REST+timedelta(days=i),'43.50')
    db.commit()
    with pytest.raises(HTTPException):finalize_billing(DateRange(start=START,end=LAST),ctx,db)
    db.rollback()
    second=finalize_billing(DateRange(start=REST,end=LAST),ctx,db)
    rb=db.query(CustomerBill).filter_by(period_id=second['period_id'],customer_id=a.id).one()
    assert D(rb.snapshot['litres'])==80
    assert D(rb.snapshot['advance_principal'])==100 and D(rb.snapshot['advance_interest'])==8
    assert D(rb.snapshot['management_deduction'])==10 and D(rb.snapshot['anamat_amount'])==160
    assert db.query(Advance).one().outstanding==900
    assert db.query(AdvanceRepayment).count()==2
    assert sum(r.amount for r in db.query(AnamatEntry).all())==220
    assert db.query(V3Notification).filter_by(kind='BILL_FINALIZED').count()==4
    assert payment_preview(second['period_id'],ctx,Response(),LAST,db)['can_export']
    assert open_segment(db,ctx.dairy.id,date(2027,1,1))==(date(2027,1,1),date(2027,1,10))

def test_import_existing_missing_only_and_review(fx,monkeypatch):
    db,ctx,f=fx;monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    other=Customer(dairy_id=ctx.dairy.id,name='Other farmer',code='4',payout_method='CASH')
    db.add(other);db.flush();other.bank_details_encrypted=bank('Other','00999999999');db.commit()
    payload=('roll,name,accountnumber,ifsc,bankname\n'+f'3,{f.name},001234567890,SBIN0008947,SBI\n'
             '4,Other farmer,99999999999,SBIN0008947,SBI\n'
             '3,Wrong name,99999999999,SBIN0008947,SBI\n').encode()
    r=import_accounts(db,ctx,payload,'bank.csv',{})
    assert r['ready']==1 and [x['status'] for x in r['rows']]==['READY','EXISTS','UNMATCHED']
    assert f.bank_details_encrypted is None
    assert '001234567890' not in str(r)
    with pytest.raises(HTTPException):import_accounts(db,ctx,payload,'bank.csv',{},True,'bad')
    db.rollback()
    assert import_accounts(db,ctx,payload,'bank.csv',{},True,r['digest'])['saved']==1
    assert decrypt_details(f.bank_details_encrypted)['account_number']=='001234567890'
    assert decrypt_details(other.bank_details_encrypted)['account_number']=='00999999999'
    assert import_accounts(db,ctx,payload,'bank.csv',{})['ready']==0

def test_quality_and_missing_bank(fx,monkeypatch):
    db,ctx,f=fx;monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:END)
    f.payout_method='BANK';make_milk(db,ctx,f,START);db.commit()
    db.add(SettlementCreditDraft(dairy_id=ctx.dairy.id,customer_id=f.id,start_date=START,
        end_date=LAST,kind='ANAMAT',value=D('0'),created_by=ctx.user.id))
    db.commit()
    data=bill_preview(ctx,START,END,db)
    assert {i['code'] for i in data['bank_issues']}=={'DAIRY',f.code}
    assert quality(D('3'))=='3.0' and quality(D('3.250'))=='3.25'
    assert 'FAT 3.0 | SNF 8.0 | ₹435.00 | दर ₹43.50' in milk_message(START,'morning',10,3,8,D('43.5'),435)

    # Missing farmer accounts do not block sending real bills.
    result=finalize_billing(FinalizeBillingIn(start=START,end=END,early_close=True),ctx,db)
    draft=db.query(SettlementCreditDraft).one()
    assert draft.start_date==REST and draft.end_date==LAST
    from app.routes.experience import credit_register
    assert credit_register('ANAMAT',REST,LAST,ctx,db)['rows'] is not None
    assert not payment_preview(result['period_id'],ctx,Response(),END,db)['can_export']
