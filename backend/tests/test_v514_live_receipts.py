"""Operational totals are read-only; receipt posting remains atomic/idempotent."""
from decimal import Decimal as D
import pytest
from test_v513_feed_accounts import fx513, DAY
from app.models import (FeedProduct, StockPurchase, FeedDealerPayment, LedgerEntry,
                         V3MilkCollection, V3MilkValuation, V3Notification,
                         V3OutboxEvent, MilkRateChart, MilkDispatch)
from app.services.feed_accounts import create_dealer, purchase_receipt, payment, accounts
from app.services.feed_inventory import FeedInventoryError
from app.services.owner_milk_sales import daily_owner_summary, live_milk_summary, milk_days
from app.services.quantity_alerts import three_day_baselines
from datetime import timedelta


def test_live_unconfirmed_milk_is_not_posted_or_messaged(fx513):
    db = fx513
    db.add(MilkRateChart(dairy_id=1, version=1, name='Rate', milk_type='cow',
        chart_type='FIXED_RATE', fixed_rate=D('40'), status='ACTIVE',
        effective_from=DAY, created_by=1))
    db.add(V3MilkCollection(dairy_id=1,farmer_id=1,collector_id=1,collection_date=DAY,
        shift='morning',milk_type='cow',quantity_litres=10,collector_fat=D('3.5'),
        collector_snf=D('8.5'),state='RECEIVED',delivery_state='CHECK',client_request_id='live-1'))
    db.add(MilkDispatch(dairy_id=1,dispatch_date=DAY,shift='morning',milk_type='cow',
        litres=10,amount=450,buyer='Buyer',fat=D('3.7'),snf=D('8.6'),approval_status='PENDING'))
    db.commit()
    preview=live_milk_summary(db,1,DAY)
    assert D(preview['incoming_litres'])==10 and D(preview['incoming_amount'])==400
    assert D(preview['outgoing_amount'])==450 and D(preview['milk_margin'])==50
    assert D(preview['shifts']['morning']['margin'])==50 and preview['shifts']['evening']['margin'] is None
    assert D(preview['incoming_fat'])==D('3.5')
    old=milk_days(db,1,DAY,DAY)[DAY]
    assert old['incoming_amount']==old['outgoing_amount']==0
    summary=daily_owner_summary(db,1,DAY)
    assert D(summary['operational']['milk_margin'])==50
    assert summary['pending_sales_global_count']==1 and summary['pending_review_count']==1
    assert db.query(V3MilkValuation).count()==db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==0
    assert db.query(LedgerEntry).count()==0
    assert db.query(V3MilkCollection).one().delivery_state=='CHECK'
    assert db.query(MilkDispatch).one().approval_status=='PENDING'
    assert D(live_milk_summary(db,2,DAY)['incoming_litres'])==0


def test_recent_single_day_is_an_advisory_baseline(fx513):
    db=fx513
    db.add(V3MilkCollection(dairy_id=1,farmer_id=1,collector_id=1,collection_date=DAY-timedelta(days=1),
        shift='morning',milk_type='cow',quantity_litres=3,state='PRICED',delivery_state='SENT',
        client_request_id='previous-1'))
    db.commit()
    assert three_day_baselines(db,1,DAY,[1],shift='morning')[(1,'cow','morning')]==3
    assert not three_day_baselines(db,1,DAY,[1],shift='evening')
    assert not three_day_baselines(db,2,DAY,[1])


def test_multiline_receipt_atomic_retry_and_later_payment(fx513):
    db=fx513
    db.add(FeedProduct(id=2,dairy_id=1,product_name='Second',product_code='F2',unit='BAG',
        stock_quantity=20,purchase_price=50,selling_price=60,average_cost=50))
    d=create_dealer(db,1,'Dealer')
    db.commit()
    body=dict(dealer_id=d.id,purchase_date=DAY,paid_amount=D('300'),payment_method='UPI',
        idempotency_key='multi-receipt-1',
        lines=[dict(product_id=1,quantity=D('10'),purchase_rate=D('100'),selling_price=D('200')),
               dict(product_id=2,quantity=D('2'),purchase_rate=D('50'),selling_price=D('60'))])
    result=purchase_receipt(db,1,1,body)
    db.commit()
    assert D(result['total'])==1100 and len(result['ids'])==2
    assert purchase_receipt(db,1,1,body)==result
    db.commit()
    assert db.query(StockPurchase).count()==2
    assert db.query(FeedDealerPayment).count()==1
    assert db.get(FeedProduct,1).stock_quantity==110 and db.get(FeedProduct,2).stock_quantity==22
    assert D(accounts(db,1,DAY,DAY)['dealer_due'])==800
    payment(db,1,1,d.id,DAY,D('200'),'CASH','later-payment')
    db.commit()
    assert D(accounts(db,1,DAY,DAY)['dealer_due'])==600
    with pytest.raises(FeedInventoryError):
        purchase_receipt(db,1,1,{**body,'paid_amount':D('301')})
    db.rollback()
    with pytest.raises(FeedInventoryError):
        purchase_receipt(db,1,1,{**body,'idempotency_key':'broken-receipt',
            'lines':[body['lines'][0],{**body['lines'][1],'product_id':999}]})
    db.rollback()
    assert db.query(StockPurchase).count()==2 and db.get(FeedProduct,1).stock_quantity==110
    assert db.query(FeedDealerPayment).count()==2 and db.query(LedgerEntry).count()==0
