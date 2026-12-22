from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.models import Advance, AdvanceRepayment, AnamatEntry, CustomerBill, FeedSale, LedgerEntry, DairyFinancialPolicy
from app.routes.experience import (DateRange, RecoveryPriorityIn, recovery_priority, save_recovery_priority,
    bill_preview, finalize_billing, download_finalized_bills_pdf)
from app.services.recovery import allocate, DEFAULT_PRIORITY, previous_lots
from app.services.bill_presentation import bill_breakdown
from test_v381_billing_v3_reconciliation import fx, v3, START, END
from test_v446_bill_layout import count_pages

D = Decimal
NEXT_START, NEXT_END = END+timedelta(days=1), END+timedelta(days=10)


def pay(db, ctx, farmer, day, amount):
    # Legacy feed inventory debit is an existing supported input.
    db.add(LedgerEntry(dairy_id=ctx.dairy.id, customer_id=farmer.id, entry_type='feed_debit',
        amount=-D(amount), entry_date=day, reference='manual-feed-'+str(day)))


def term(db, ctx, farmer, start, end):
    return next(b for b in bill_preview(ctx,start,end,db)['bills'] if b['customer_id']==farmer.id)


def test_feed_partial_recovery_on_two_finalized_terms(fx):
    db, ctx, farmer = fx
    # V3 helper prices at 41; 50L = 2,050, feed = 3,050, leaves exactly 1000.
    v3(db,ctx,farmer,litres='50')
    pay(db,ctx,farmer,START,'3050')
    db.commit()
    one=term(db,ctx,farmer,START,END)
    assert one['payable']=='0.00' and one['feed_amount']=='2050.00'
    assert one['feed_purchase_amount']=='3050.00'
    assert one['carry_forward']=='1000.00' and one['outstanding_total']=='1000.00'
    row=one['bill_breakdown']['finance_deductions'][0]
    assert row['label']=='पशुखाद्य' and row['outstanding']=='1000.00'
    assert sum(D(x['amount']) for x in one['bill_breakdown']['feed_register'])==D('3050')
    first=finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']
    frozen=db.query(CustomerBill).one().snapshot
    assert frozen['recovery']['closing_lots']==[{'category':'feed','origin':str(END),'amount':'1000.00'}]
    v3(db,ctx,farmer,day=NEXT_START,litres='60')
    pay(db,ctx,farmer,NEXT_START,'500')
    db.commit()
    two=term(db,ctx,farmer,NEXT_START,NEXT_END)
    assert two['opening_carry_forward']=='1000.00'
    assert two['feed_amount']=='1500.00' and two['feed_purchase_amount']=='500.00'
    assert two['payable']=='960.00' and two['outstanding_total']=='0.00'
    rows=two['bill_breakdown']['finance_deductions']
    assert [(r['label'],r['recovered'],r['outstanding']) for r in rows]==[
        ('मागील पशुखाद्य बाकी','1000.00','0.00'),('पशुखाद्य','500.00','0.00')]
    result=finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)
    assert db.query(CustomerBill).filter_by(period_id=first['period_id']).one().snapshot==frozen
    assert len(db.query(LedgerEntry).filter_by(entry_type='feed_debit').all())==2
    assert download_finalized_bills_pdf(result['period_id'],ctx,None,db).body.startswith(b'%PDF-')
    # Repeated finalization leaves the same snapshots and no extra postings.
    assert finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)['already_finalized']
    assert db.query(CustomerBill).count()==2


def test_priority_and_unpaid_installment_are_not_principal_paid(fx):
    db,ctx,farmer=fx
    ctx.membership=SimpleNamespace(role='OWNER')
    assert recovery_priority(ctx,db)['priority']==list(DEFAULT_PRIORITY)
    db.add(Advance(dairy_id=ctx.dairy.id,customer_id=farmer.id,principal=1000,outstanding=1000,
        installment=600,advance_date=START,term_interest_rate=10,created_by=ctx.user.id))
    v3(db,ctx,farmer,litres='10')  # 410
    pay(db,ctx,farmer,START,'410')
    db.commit()
    first=term(db,ctx,farmer,START,END)
    assert first['advance_principal']=='0.00' and first['advance_interest']=='0.00'
    assert first['outstanding_total']=='1100.00'  # full principal plus unpaid interest, not 600 twice
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert db.query(Advance).one().outstanding==D('1000') and db.query(AdvanceRepayment).count()==0
    order=['advance_principal','advance_interest']+[c for c in DEFAULT_PRIORITY if c not in ('advance_principal','advance_interest')]
    assert save_recovery_priority(RecoveryPriorityIn(priority=order),ctx,db)=={'priority':order}
    assert recovery_priority(ctx,db)['priority']==order
    v3(db,ctx,farmer,day=NEXT_START,litres='30')  # 1230
    db.commit()
    two=term(db,ctx,farmer,NEXT_START,NEXT_END)
    cat=two['recovery']['categories']['advance_principal']
    assert cat['old_due']=='600.00' and cat['new_due']=='400.00'
    assert two['advance_principal']=='1000.00'
    assert two['advance_interest']=='200.00' # last term's unpaid + this term's current
    assert two['payable']=='30.00' and two['outstanding_total']=='0.00'
    finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)
    assert db.query(Advance).one().outstanding==D('0')
    repay=db.query(AdvanceRepayment).one()
    assert repay.amount==D('1000') and repay.interest==D('200')
    # Earlier finalized amounts and their original recovery order remain unchanged.
    assert term(db,ctx,farmer,START,END)['recovery']['priority']==list(DEFAULT_PRIORITY)
    with pytest.raises(ValidationError):
        RecoveryPriorityIn(priority=['feed']*len(DEFAULT_PRIORITY))
    with pytest.raises(HTTPException) as conflict:
        finalize_billing(DateRange(start=START-timedelta(days=10),end=START-timedelta(days=1)),ctx,db)
    assert conflict.value.status_code==409


@pytest.mark.parametrize('category',[c for c in DEFAULT_PRIORITY if c not in ('legacy','advance_principal','advance_interest')])
def test_every_nonloan_category_keeps_fifo_lots(category):
    r=allocate('80.13',{category:'100.50'},None,[],DEFAULT_PRIORITY,'2026-11-10')
    assert r['total_overdue']=='20.37'
    nxt=allocate('25.37',{category:'20.25'},{'recovery':r},[],DEFAULT_PRIORITY,'2026-11-20')
    c=nxt['categories'][category]
    assert c['old_recovered']=='20.37' and c['old_remaining']=='0.00'
    assert c['new_recovered']=='5.00' and c['new_remaining']=='15.25'
    assert nxt['total_outstanding']=='15.25'
    assert nxt['closing_lots'][0]['origin']=='2026-11-20'


def test_legacy_balance_carried_once_without_guessing_category():
    r=allocate(50,{'feed':30},{'end':'2026-11-10','carry_forward':'80.00'},[],DEFAULT_PRIORITY,'2026-11-20')
    assert r['categories']['legacy']['old_remaining']=='30.00'
    assert r['categories']['feed']['new_remaining']=='30.00'
    nxt=allocate(60,{}, {'recovery':r, 'carry_forward':60},[],DEFAULT_PRIORITY,'2026-11-30')
    assert nxt['total_recovered']=='60.00' and nxt['total_outstanding']=='0.00'


def test_unfunded_anamat_not_posted_or_available(fx):
    db,ctx,farmer=fx
    db.add(DairyFinancialPolicy(dairy_id=ctx.dairy.id,version=1,effective_from=START,
        anamat_enabled=True,anamat_rate=2,created_by=ctx.user.id))
    v3(db,ctx,farmer,litres='10')
    pay(db,ctx,farmer,START,'410')
    db.commit()
    first=term(db,ctx,farmer,START,END)
    assert first['anamat_amount']=='0.00' and first['anamat_due_current']=='20.00'
    assert first['anamat_balance']=='0.00' and first['outstanding_total']=='20.00'
    from app.services.settlements import SettlementService
    assert SettlementService(db,ctx.dairy.id).available_anamat(START,END)[farmer.id]==D('0')
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert db.query(AnamatEntry).count()==0
    v3(db,ctx,farmer,day=NEXT_START,litres='10')
    db.commit()
    later=term(db,ctx,farmer,NEXT_START,NEXT_END)
    assert later['anamat_amount']=='40.00' and later['anamat_balance']=='40.00'
    finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)
    assert db.query(AnamatEntry).one().amount==D('40')


def test_closed_principal_can_still_have_unpaid_interest():
    r=allocate(100,{},None,[{'advance_id':1,'opening_principal':100,'installment':100,'interest':10}],
        ['advance_principal']+[c for c in DEFAULT_PRIORITY if c!='advance_principal'],'2026-11-10')
    assert r['repayments'][0]['closing_principal']=='0.00'
    assert r['total_outstanding']=='10.00'
    nxt=allocate(10,{}, {'recovery':r},[],DEFAULT_PRIORITY,'2026-11-20')
    assert nxt['repayments'][0]['interest']=='10.00' and nxt['total_outstanding']=='0.00'


def test_user_exact_two_bill_example():
    one=allocate(2000,{'feed':3000},None,[],DEFAULT_PRIORITY,'2026-11-10')
    assert one['payout']=='0.00' and one['total_outstanding']=='1000.00'
    two=allocate(2500,{'feed':500},{'recovery':one},[],DEFAULT_PRIORITY,'2026-11-20')
    assert two['categories']['feed']['old_recovered']=='1000.00'
    assert two['categories']['feed']['new_recovered']=='500.00'
    assert two['payout']=='1000.00' and two['total_outstanding']=='0.00'


def test_priority_changes_what_is_unpaid():
    planned=[{'advance_id':1,'opening_principal':1000,'installment':500,'interest':0}]
    first=allocate(2000,{'feed':3000},None,planned,DEFAULT_PRIORITY,'2026-11-10')
    reordered=['advance_principal']+[c for c in DEFAULT_PRIORITY if c!='advance_principal']
    second=allocate(2000,{'feed':3000},None,planned,reordered,'2026-11-10')
    assert first['categories']['feed']['outstanding']=='1000.00'
    assert first['categories']['advance_principal']['outstanding']=='1000.00'
    assert second['categories']['feed']['outstanding']=='1500.00'
    assert second['categories']['advance_principal']['outstanding']=='500.00'
    assert first['total_outstanding']==second['total_outstanding']=='2000.00'
