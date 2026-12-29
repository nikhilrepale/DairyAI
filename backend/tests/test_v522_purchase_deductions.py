from decimal import Decimal as D
from datetime import timedelta
import pytest
from fastapi import HTTPException
from test_v513_feed_accounts import fx513, DAY, sell
from test_v516_purchase_register import fixtures, line, wire
from app.models import FeedProduct, FeedDealerPayment, StockPurchase, LedgerEntry, V3Notification, AuditLog, Advance
from app.services.feed_purchase_register import confirm_batch, correct_receipt, correct_payment, pay_receipt
from app.services.feed_inventory import FeedInventoryError
from app.services.recovery import allocate
from app.services.term_deductions import preview, read_limits, boost_installments


def test_single_post_with_payment_retry_add_stock_and_correct_payment(fx513):
    db=fx513;a,_,_=fixtures(db)
    body=dict(idempotency_key='v522-one-confirm',lines=[line(a)],payment=dict(amount=D(200),method='CASH',paid_on=DAY))
    receipt=confirm_batch(db,1,1,body)['receipts'][0];db.commit()
    ref=receipt['receipt'];assert D(receipt['due'])==300 and D(receipt['paid'])==200
    assert confirm_batch(db,1,1,body)['receipts'][0]==receipt;db.commit()
    assert db.query(StockPurchase).count()==db.query(FeedDealerPayment).count()==1
    with pytest.raises(FeedInventoryError):
        confirm_batch(db,1,1,{**body,'idempotency_key':'v522-duplicate'})
    db.rollback()
    additions=dict(idempotency_key='v522-add-product',changes=[],additions=[wire(line(a,2,q='2',buy='50',sell='60'))])
    corrected=correct_receipt(db,1,1,ref,additions);db.commit()
    assert len(corrected['lines'])==2 and D(corrected['due'])==400
    assert correct_receipt(db,1,1,ref,additions)==corrected;db.commit()
    old=corrected['payments'][0]
    payment=dict(request_key='v522-fix-payment',payment_id=old['id'],paid_on=DAY,amount=D(250),method='UPI',
                 expected=dict(paid_on=DAY,amount=D(200),method='CASH'))
    result=correct_payment(db,1,1,ref,payment);db.commit()
    assert D(result['paid'])==250 and D(result['due'])==350 and db.query(FeedDealerPayment).count()==1
    assert correct_payment(db,1,1,ref,payment)==result;db.commit()
    assert db.query(AuditLog).filter_by(action='feed_receipt_payment_correction').count()==1
    assert db.query(LedgerEntry).count()==db.query(V3Notification).count()==0
    assert db.get(FeedProduct,1).stock_quantity==105 and db.get(FeedProduct,2).stock_quantity==22


def test_invalid_initial_payment_never_posts_stock(fx513):
    db=fx513;a,_,_=fixtures(db)
    with pytest.raises(FeedInventoryError):
        confirm_batch(db,1,1,dict(idempotency_key='v522-invalid-payment',lines=[line(a)],payment=dict(amount=D(600),method='CASH',paid_on=DAY)))
    db.rollback()
    assert db.query(StockPurchase).count()==db.query(FeedDealerPayment).count()==0
    assert db.get(FeedProduct,1).stock_quantity==100


def test_term_cap_zero_and_partial_carry(fx513):
    db=fx513
    sell(db,'v522-feed-deduction',notify=True);db.commit()
    end=DAY+timedelta(days=10)
    initial=preview(db,1,DAY,end)
    assert D(initial['rows'][0]['feed_new'])==400
    saved=preview(db,1,DAY,end,{1:{'feed':'0','advance':None}},initial['revision'],True,1)
    assert D(saved['rows'][0]['feed_remaining'])==400
    assert read_limits(db,1,DAY)[0][1]['feed']=='0'
    assert read_limits(db,2,DAY)[0]=={} and read_limits(db,1,end+timedelta(days=1))[0]=={}
    assert db.query(LedgerEntry).count()==1 and db.query(V3Notification).count()==1
    with pytest.raises(HTTPException) as err:
        preview(db,1,DAY,end,{1:{'feed':'100','advance':None}},initial['revision'],True,1)
    assert err.value.status_code==409


def test_caps_use_recovery_priority_and_preserve_debt():
    old={'recovery':{'version':458,'closing_lots':[{'category':'advance_principal','advance_id':1,'origin':'2026-12-10','amount':'100'}]}}
    plan=[dict(advance_id=1,opening_principal='1000',installment='200',interest='10')]
    boost_installments(plan,old,D(500))
    assert D(plan[0]['installment'])==400
    out=allocate(D(1000),{'feed':D(400)},old,plan,None,DAY,limits={'feed':D(0),'advance_principal':D(250)})
    assert D(out['categories']['feed']['outstanding'])==400
    assert D(out['categories']['advance_principal']['recovered'])==250
    assert D(out['repayments'][0]['closing_principal'])==750


def test_setup_repair_requires_explicit_original_approval(fx513):
    from app.models import DairyRuleAccess, DairyKapatVersion, MilkRateChart
    from app.services.kapat import repair_onboarding, pending
    from app.services.audit import record_audit
    db=fx513
    row=DairyKapatVersion(dairy_id=1,approved_by=1,effective_from=DAY,approval_note='Owner approved',definition={'enabled':[]})
    chart=MilkRateChart(dairy_id=1,version=1,name='Purchase',milk_type='cow',purpose='PURCHASE',chart_type='FIXED_RATE',status='ACTIVE',effective_from=DAY,fixed_rate=D(40),created_by=1)
    db.add_all([row,chart]);db.flush()
    access=DairyRuleAccess(dairy_id=1,onboarding={'ready':False,'version_id':row.id,'chart_id':chart.id,'approved_by':1,'approval_note':'Owner approved'})
    db.add(access);db.commit()
    with pytest.raises(HTTPException):
        repair_onboarding(db,1,1)
    db.rollback()
    record_audit(db,1,1,'KAPAT_PUBLISH','dairy',1,{'version_id':row.id,'approval_note':'Owner approved'})
    db.commit()
    assert pending(db,1) and repair_onboarding(db,1,1)
    db.commit()
    assert not pending(db,1) and not repair_onboarding(db,1,1)
    assert db.query(DairyKapatVersion).count()==1


def test_deduction_overrides_use_real_settlement_and_do_not_mutate_loan(fx513, monkeypatch):
    from app.services.settlements import SettlementService
    from app.models import Customer
    db=fx513
    sell(db,'v522-earnings-feed',notify=True)
    loan=Advance(dairy_id=1,customer_id=1,principal=D(1000),outstanding=D(1000),installment=D(100),
                 term_interest_rate=D(0),advance_date=DAY,created_by=1)
    db.add(loan);db.commit()
    # Inject a valued collection at the existing settlement reader boundary; not
    # a separate arithmetic engine. All other obligations use the real database.
    prepared=SettlementService._prepare_milk_lines
    def milk(self,c,lines):
        if c.id==1:
            return [dict(date=str(DAY),litres='25',amount='1000',rate='40',milk_type='cow',session='morning',scan_row_id=None,v3_collection_id=None)]
        return prepared(self,c,lines)
    monkeypatch.setattr(SettlementService,'_prepare_milk_lines',milk)
    end=DAY+timedelta(days=10)
    original=preview(db,1,DAY,end)
    assert D(original['rows'][0]['feed_recovered'])==400
    assert D(original['rows'][0]['projection']['advance_default'])==100
    assert D(original['rows'][0]['feed_due'])==400
    assert D(original['totals']['litres'])==25 and D(original['totals']['gross'])==1000
    saved=preview(db,1,DAY,end,{1:{'feed':'0','advance':'250'}},original['revision'],True,1)
    row=saved['rows'][0]
    assert D(row['feed_recovered'])==0 and D(row['feed_remaining'])==400
    assert D(row['advance_recovered'])==250 and D(row['advance_remaining'])==750
    assert D(row['projection']['advance_default'])==100  # reset must undo a boosted cap
    actual=SettlementService(db,1).customer_preview(db.get(Customer,1),DAY,end)
    assert D(actual['feed_amount'])==0 and D(actual['advance_principal'])==250
    assert db.get(Advance,loan.id).outstanding==1000 and db.get(Advance,loan.id).installment==100

@pytest.mark.parametrize("approved_by_admin", [False, True])
def test_v523_invite_precheck_recovers_only_audited_initial_setup(fx513, approved_by_admin):
    from app.models import DairyRuleAccess, DairyKapatVersion, MilkRateChart
    from app.services.kapat import pending, require_ready
    from app.services.audit import record_audit
    db=fx513
    row=DairyKapatVersion(dairy_id=1,approved_by=1,effective_from=DAY,
                         approval_note='Initial owner approval',definition={'enabled':[]})
    chart=MilkRateChart(dairy_id=1,version=1,name='Purchase',milk_type='cow',
                       purpose='PURCHASE',chart_type='FIXED_RATE',status='ACTIVE',
                       effective_from=DAY,fixed_rate=D(40),created_by=1)
    db.add_all([row,chart]);db.flush()
    db.add(DairyRuleAccess(dairy_id=1,onboarding={'ready':False}))
    db.commit()
    record_audit(db,1,1,'KAPAT_PUBLISH','dairy',1,{'version_id':row.id,
        'approval_note':row.approval_note,'chart_id':chart.id,'setup_confirmed':False,'owner_confirmed':True})
    db.commit()
    with pytest.raises(HTTPException):
        require_ready(db,1,1)
    db.rollback()
    assert pending(db,1)
    record_audit(db,1,1,'KAPAT_PUBLISH','dairy',1,{'version_id':row.id,
        'approval_note':row.approval_note,'chart_id':chart.id,'setup_confirmed':True,'owner_confirmed':not approved_by_admin,'initial_admin_approved':approved_by_admin})
    db.commit()
    require_ready(db,1,1)
    db.commit()
    assert not pending(db,1)
    assert db.query(DairyKapatVersion).count()==1
