"""New register rules must not create a second stock, money or message journal."""
from datetime import timedelta
from decimal import Decimal as D
import pytest

from test_v513_feed_accounts import fx513, DAY, sell
from test_v516_purchase_register import fixtures, line
from app.models import FeedProduct, FeedSale, FeedDealerPayment, StockPurchase, LedgerEntry, V3Notification, V3OutboxEvent
from app.services.feed_inventory import FeedInventoryError
from app.services.feed_purchase_register import (confirm_batch, purchase_calendar, pay_receipt,
                                                 allocate_dealer_payment, receipt_summary, dealer_receipt_history)
from app.services.feed_accounts import accounts


def test_duplicate_sale_rejected_before_stock_billing_or_notification(fx513):
    db = fx513
    sale, created = sell(db, 'v519-first-sale')
    db.commit()
    assert created and db.get(FeedProduct, 1).stock_quantity == 98
    replay, created = sell(db, 'v519-first-sale')
    assert not created and replay.id == sale.id
    db.commit()
    with pytest.raises(FeedInventoryError, match='खाद्य आधीच'):
        sell(db, 'v519-second-sale', 'CASH', amount='400')
    db.rollback()
    assert db.query(FeedSale).count() == db.query(LedgerEntry).count() == 1
    assert db.query(V3Notification).count() == db.query(V3OutboxEvent).count() == 1
    assert db.get(FeedProduct, 1).stock_quantity == 98
    sell(db, 'v519-different-day', day=DAY+timedelta(days=1))
    db.commit()
    assert db.get(FeedProduct, 1).stock_quantity == 96


def test_purchase_same_vendor_day_and_allocation_are_atomic(fx513):
    db = fx513
    a,b,_ = fixtures(db)
    first_body = {'idempotency_key':'v519-first-receipt','lines':[line(a),line(a,2,q='2',buy='50',sell='60')]}
    first = confirm_batch(db,1,1,first_body)['receipts'][0]
    db.commit()
    assert confirm_batch(db,1,1,first_body)['receipts'][0]['receipt']==first['receipt']
    db.commit()
    with pytest.raises(FeedInventoryError, match='आधीच'):
        confirm_batch(db,1,1,{'idempotency_key':'v519-duplicate-receipt','lines':[line(a,2),line(b)]})
    db.rollback()
    assert db.query(StockPurchase).count()==2
    assert db.get(FeedProduct,1).stock_quantity==105
    second=confirm_batch(db,1,1,{'idempotency_key':'v519-next-receipt','lines':[line(a,day=DAY+timedelta(days=1),q='3')]})['receipts'][0]
    other=confirm_batch(db,1,1,{'idempotency_key':'v519-other-vendor','lines':[line(b,2)]})['receipts'][0]
    db.commit()
    paid_on=DAY+timedelta(days=1)
    pay_receipt(db,1,1,first['receipt'],{'amount':D('100'),'paid_on':paid_on,'method':'CASH','request_key':'v519-specific-payment'})
    db.commit()
    req={'amount':D('650'),'paid_on':paid_on,'method':'UPI','request_key':'v519-allocate-payment'}
    result=allocate_dealer_payment(db,1,1,a,req)
    db.commit()
    assert [D(p['amount']) for p in result['payments']]==[500,150]
    assert D(receipt_summary(db,1,first['receipt'])['due'])==0
    assert D(receipt_summary(db,1,second['receipt'])['due'])==150
    assert D(receipt_summary(db,1,other['receipt'])['paid'])==0
    assert allocate_dealer_payment(db,1,1,a,req)==result
    db.commit()
    assert db.query(FeedDealerPayment).count()==3
    assert sum(p.amount for p in db.query(FeedDealerPayment).all())==D('750')
    with pytest.raises(FeedInventoryError):
        allocate_dealer_payment(db,1,1,a,{**req,'amount':D('651')})
    db.rollback()
    cards=purchase_calendar(db,1,DAY,paid_on,detail=True,dealer_id=a)['receipts']
    assert len(cards)==2 and all(r['dealer_id']==a for r in cards)
    assert D(accounts(db,1,DAY,paid_on)['dealer_paid'])==750
    assert db.query(LedgerEntry).count()==db.query(V3Notification).count()==0

def test_dealer_history_spans_terms_and_excludes_other_dealers(fx513):
    db=fx513
    a,b,_=fixtures(db)
    ancient=DAY-timedelta(days=70)
    confirm_batch(db,1,1,{'idempotency_key':'v519-older','lines':[line(a,day=ancient)]})
    confirm_batch(db,1,1,{'idempotency_key':'v519-today','lines':[line(a,2)]})
    confirm_batch(db,1,1,{'idempotency_key':'v519-other','lines':[line(b,2)]})
    db.commit()
    result=dealer_receipt_history(db,1,a,DAY)
    assert [r['purchase_date'] for r in result['receipts']]==[str(DAY),str(ancient)]
    assert all(r['dealer_id']==a for r in result['receipts'])
    assert dealer_receipt_history(db,1,a,DAY,before=DAY)['receipts'][0]['purchase_date']==str(ancient)
