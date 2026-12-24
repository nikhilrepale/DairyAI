from datetime import date
from decimal import Decimal as D
import pytest
from fastapi import HTTPException

from test_v381_billing_v3_reconciliation import fx, v3, START, END
from app.models import (Customer, DairyBakshisRule, FarmerBakshisRule, DairyFinancialPolicy,
    V3MilkValuation, MilkBonusAward, MilkBonusV3Allocation, LedgerEntry, MilkDispatch,
    OperatingExpense, SettlementCreditDraft, MilkRateChart, ScanRow)
from app.services.bakshis import quote
from app.services.settlements import SettlementService
from app.routes.experience import (credit_register, save_credit_register, CreditBatch, CreditRow,
    finalize_billing, DateRange, manual_milk, ManualMilkIn)
from app.services.owner_milk_sales import daily_owner_summary


def farmer(db,ctx,code,mode):
    f=Customer(dairy_id=ctx.dairy.id,code=code,name=code,payout_method='CASH')
    db.add(f);db.flush()
    db.add(FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=f.id,effective_from=START,mode=mode))
    return f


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


def test_annual_and_immediate_full_bill_and_repeat_distribution(fx):
    db,ctx,f=fx
    rules(db,ctx,f)
    immediate=farmer(db,ctx,'4','IMMEDIATE')
    none=farmer(db,ctx,'5','NONE')
    row,annual=valued(db,ctx,f)
    _,daily=valued(db,ctx,immediate)
    _,optout=valued(db,ctx,none)
    assert (annual.rate_per_litre,annual.amount,annual.bakshis_withheld)==(D('43.50'),D('435'),D('15'))
    assert (daily.rate_per_litre,daily.amount,daily.bakshis_withheld)==(D('43.50'),D('435'),0)
    assert optout.rate_per_litre==42
    assert quote(db,row,D('42'),D('12'),annual)[1]==522
    db.commit()
    bills={b['customer_id']:b for b in SettlementService(db,ctx.dairy.id).term_preview(START,END)['bills']}
    assert D(bills[f.id]['anamat_amount'])==20 and D(bills[f.id]['payable'])==400
    assert D(bills[immediate.id]['payable'])==415
    rows=credit_register('REBATE',START,END,ctx,db)['rows']
    assert [(r['id'],D(r['available'])) for r in rows]==[(f.id,D('10'))]
    save_credit_register('REBATE',CreditBatch(start=START,end=END,rows=[
        CreditRow(farmer_id=f.id,value=D('1.25'),expected_litres=D('10'))]),ctx,db)
    bill=next(b for b in SettlementService(db,ctx.dairy.id).term_preview(START,END)['bills'] if b['customer_id']==f.id)
    assert D(bill['scheduled_rebate'])==D('12.50')
    assert D(bill['payable'])==D('412.50')
    assert D(bill['anamat_amount'])==20
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']
    assert db.query(MilkBonusAward).one().amount_snapshot==D('12.50')
    assert db.query(MilkBonusV3Allocation).one().collection_id==row.id
    assert db.query(LedgerEntry).filter_by(entry_type='bakshis_withheld').count()==0
    start,end=date(2026,12,1),date(2026,12,10)
    assert credit_register('REBATE',start,end,ctx,db)['rows']==[]
    valued(db,ctx,f,day=start,litres='8')
    db.commit()
    assert D(credit_register('REBATE',start,end,ctx,db)['rows'][0]['available'])==8


def test_stale_draft_and_old_client(fx):
    db,ctx,f=fx
    rules(db,ctx,f);valued(db,ctx,f)
    db.commit()
    body=CreditBatch(start=START,end=END,rows=[CreditRow(farmer_id=f.id,value=D('1.25'),expected_litres=D('9'))])
    with pytest.raises(HTTPException) as exc:save_credit_register('REBATE',body,ctx,db)
    assert exc.value.status_code==409
    db.rollback()
    # Older clients omit expected_litres, but server still snapshots the quantity.
    body.rows[0].expected_litres=None
    save_credit_register('REBATE',body,ctx,db)
    assert db.query(SettlementCreditDraft).one().eligible_litres_snapshot==10
    valued(db,ctx,f,shift='evening',litres='5');db.commit()
    preview=SettlementService(db,ctx.dairy.id).term_preview(START,END,isolate_issues=True)
    assert preview['settlement_issues'][0]['kind']=='REBATE_CHANGED'
    save_credit_register('REBATE',CreditBatch(start=START,end=END,rows=[]),ctx,db)
    assert db.query(SettlementCreditDraft).count()==0


def test_legacy_gross_and_v2_manual(fx):
    db,ctx,f=fx
    rules(db,ctx,f)
    policy=db.query(DairyBakshisRule).one();policy.chart_basis='GROSS'
    chart=db.query(MilkRateChart).one();chart.fixed_rate=D('43.5');chart.status='ACTIVE'
    immediate=farmer(db,ctx,'4','IMMEDIATE')
    db.flush()
    for customer,expected in ((f,D('43.50')),(immediate,D('43.5'))):
        response=manual_milk(ManualMilkIn(customer_id=customer.id,collection_date=START,session='morning',
            quantity=D('10'),fat=D('3.5'),snf=D('8.5')),ctx,db)
        assert D(response['rate'])==expected
    assert {r.bakshis_mode for r in db.query(ScanRow)}=={'DEFERRED','IMMEDIATE'}
    assert [r['id'] for r in credit_register('REBATE',START,END,ctx,db)['rows']]==[f.id]


def test_business_report_uses_operating_data_not_recovery(fx):
    db,ctx,f=fx
    rules(db,ctx,f);valued(db,ctx,f)
    immediate=farmer(db,ctx,'4','IMMEDIATE');valued(db,ctx,immediate)
    db.add_all([MilkDispatch(dairy_id=ctx.dairy.id,dispatch_date=START,litres=D('20'),amount=D('1000'),approval_status='LEGACY'),
               OperatingExpense(dairy_id=ctx.dairy.id,expense_date=START,category='transport',amount=D('20'))])
    db.commit()
    save_credit_register('REBATE',CreditBatch(start=START,end=END,rows=[
        CreditRow(farmer_id=f.id,value=D('1.25'),expected_litres=D('10'))]),ctx,db)
    # Invalid anamat distribution must not prevent an operating report.
    db.add(SettlementCreditDraft(dairy_id=ctx.dairy.id,customer_id=f.id,start_date=START,end_date=END,
        kind='ANAMAT',value=D('999'),created_by=ctx.user.id));db.commit()
    summary=daily_owner_summary(db,ctx.dairy.id,START)
    report=SettlementService(db,ctx.dairy.id).business_report(START,END)
    assert D(summary['milk_margin'])==D(report['milk_margin'])==130
    assert D(report['scheduled_bonus'])==D('12.50')
    assert D(report['estimated_surplus'])==D('112.50')
    assert D(report['daily'][0]['milk_margin'])==130
    assert D(report['daily'][-1]['scheduled_bonus'])==D('12.50')
    assert report['complete']


def test_previous_reserve_is_not_annual_eligible_or_new_expense(fx):
    db,ctx,f=fx
    rules(db,ctx,f)
    row=v3(db,ctx,f)
    val=db.query(V3MilkValuation).one()
    val.bakshis_mode='DEFERRED';val.bakshis_rate=D('1.5');val.bakshis_added_to_chart=True
    val.bakshis_withheld=D(15);val.amount=D(435);val.rate_per_litre=D('43.5')
    db.add(MilkDispatch(dairy_id=ctx.dairy.id,dispatch_date=START,litres=D(10),amount=D(500),approval_status='LEGACY'))
    db.commit()
    assert credit_register('REBATE',START,END,ctx,db)['rows']==[]
    assert D(credit_register('BAKSHIS',START,END,ctx,db)['rows'][0]['available'])==15
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    start,end=date(2026,12,1),date(2026,12,10)
    db.add(MilkDispatch(dairy_id=ctx.dairy.id,dispatch_date=start,litres=D(10),amount=D(500),approval_status='LEGACY'))
    v3(db,ctx,f,day=start)
    from app.models import V3MilkCollection
    current_cost=db.query(V3MilkValuation).join(V3MilkCollection).filter(V3MilkCollection.collection_date==start).one().amount
    db.commit()
    save_credit_register('BAKSHIS',CreditBatch(start=start,end=end,rows=[
        CreditRow(farmer_id=f.id,value=D(15))],full_balance=True),ctx,db)
    report=SettlementService(db,ctx.dairy.id).business_report(start,end)
    assert D(report['annual_bonus'])==0 and D(report['scheduled_bonus'])==0
    assert D(report['estimated_surplus'])==D(500)-current_cost
    finalize_billing(DateRange(start=start,end=end),ctx,db)
    assert D(SettlementService(db,ctx.dairy.id).business_report(start,end)['estimated_surplus'])==D(500)-current_cost
    assert db.query(LedgerEntry).filter_by(entry_type='bakshis_release').one().amount==15
