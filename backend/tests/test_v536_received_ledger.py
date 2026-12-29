"""New simplified receipt format must not infer a payment method or change billing."""
from decimal import Decimal as D
import pytest
from test_v533_feed_split import fx513, DAY, new_sale
from test_v529_bulk_history import ctx, line
from app.models import FeedProduct, LedgerEntry, V3Notification
from app.schemas import FeedSaleIn
from app.services.feed_accounts import accounts
from app.routes.term_ledger import FeedBatchIn, revise_feed_batch


@pytest.mark.parametrize('received', ['0','150','400'])
def test_received_only_payment_keeps_ledger_and_messages(fx513, received):
    db=fx513
    sale,created=new_sale(db,'v536-received-001','RECEIVED',received)
    db.commit()
    assert created
    paid=D(received)
    assert sale.paid_amount==paid and sale.bill_amount==400-paid
    assert sale.payment_mode==('RECEIVED' if paid else 'BILL')
    assert db.get(FeedProduct,1).stock_quantity==98
    assert sum((r.amount for r in db.query(LedgerEntry)),D(0))==paid-400
    report=accounts(db,1,DAY,DAY)
    assert D(report['unclassified_received'])==paid
    assert D(report['cash_received'])==D(report['upi_received'])==0
    assert 'UPI' not in db.query(V3Notification).one().message
    assert 'रोख' not in db.query(V3Notification).one().message
    _,created=new_sale(db,'v536-received-001','RECEIVED',received)
    assert not created and db.query(V3Notification).count()==1


def test_received_batch_correction_preserves_neutral_method(fx513):
    db=fx513
    sale,_=new_sale(db,'v536-received-002','RECEIVED','150')
    db.commit()
    change={**line(sale,3),'expected_received_amount':'150','cash_received_amount':'200'}
    result=revise_feed_batch(FeedBatchIn(request_id='v536-edit-request-001',changes=[change]),ctx(),db)
    assert result['changed']==1
    db.refresh(sale)
    assert sale.payment_mode=='RECEIVED' and sale.paid_amount==200 and sale.bill_amount==400
    assert sum((r.amount for r in db.query(LedgerEntry)),D(0))==-400


def test_received_only_requires_explicit_amount():
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        FeedSaleIn(customer_id=1,sale_date=DAY,idempotency_key='v536-no-amount',items=[{'product_id':1,'quantity':'1'}],payment_mode='RECEIVED')


def test_trader_ledger_running_balance_and_grouped_payment(fx513):
    from datetime import timedelta
    from app.services.feed_accounts import create_dealer
    from app.services.feed_purchase_register import confirm_batch, allocate_dealer_payment, purchase_calendar
    from app.routes.feed_inventory import dealer_ledger
    from test_v516_purchase_register import line as buy_line
    db=fx513
    d=create_dealer(db,1,'Trader',opening_balance=D('100'),opening_date=DAY-timedelta(days=2))
    db.commit()
    confirm_batch(db,1,1,{'idempotency_key':'v536-buy-first','lines':[buy_line(d.id,day=DAY-timedelta(days=1))]})
    confirm_batch(db,1,1,{'idempotency_key':'v536-buy-second','lines':[buy_line(d.id,day=DAY)]})
    db.commit()
    request={'amount':D('750'),'paid_on':DAY,'method':'CASH','request_key':'v536-grouped-payment'}
    allocate_dealer_payment(db,1,1,d.id,request)
    db.commit()
    data=dealer_ledger(d.id,DAY,DAY,ctx(),db)
    assert D(data['opening_at_start'])==600
    assert D(data['term_purchases'])==500 and D(data['term_paid'])==750
    assert D(data['dealer']['balance'])==350
    assert len(data['payments'])==2
    assert len({p['transaction_key'] for p in data['payments']})==1
    assert sum(D(p['amount']) for p in data['payments'])==750
    cards=purchase_calendar(db,1,DAY,DAY,detail=True)['receipts']
    assert cards[0]['items']==[{'name':'Feed','quantity':'5.000'}]
