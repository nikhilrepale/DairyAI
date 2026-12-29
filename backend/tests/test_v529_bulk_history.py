from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from test_v513_feed_accounts import fx513, DAY, sell
from app.models import Customer, FeedProduct, FeedSale, LedgerEntry, V3Notification, V3OutboxEvent
from app.routes.term_ledger import (
    FeedBatchIn, FeedCorrectionSendIn, revise_feed_batch, pending_feed_corrections,
    send_feed_corrections, FeedVoidIn, void_feed_sale,
)


def ctx(dairy=1):
    return SimpleNamespace(dairy=SimpleNamespace(id=dairy),user=SimpleNamespace(id=1),
                           membership=SimpleNamespace(role='OWNER'))


def line(sale, qty, farmer=None):
    item=sale.items[0]
    return dict(sale_id=sale.id,item_id=item.id,expected_farmer_id=sale.customer_id,
        expected_product_id=item.product_id,expected_quantity=str(item.quantity),
        expected_price=str(item.selling_price),expected_sale_total=str(sale.total_amount),
        farmer_id=farmer or sale.customer_id,product_id=item.product_id,
        quantity=str(qty),expected_catalog_price='200.00')


def test_atomic_edit_and_confirm_messages_once(fx513):
    db=fx513
    db.add(Customer(id=3,dairy_id=1,code='14',name='New farmer'));db.commit()
    a,_=sell(db,'v529-first-sale'); b,_=sell(db,'v529-second-sale',day=DAY+timedelta(days=1))
    db.commit()
    data=FeedBatchIn(request_id='v529-batch-request-0001',changes=[line(a,3,3),line(b,4)])
    result=revise_feed_batch(data,ctx(),db)
    assert result['changed']==2 and result['farmer_count']==2 and result['message_count']==3
    assert db.get(FeedProduct,1).stock_quantity==93
    assert db.get(FeedSale,a.id).customer_id==3
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==2
    by_farmer={i:sum((x.amount for x in db.query(LedgerEntry).filter_by(customer_id=i)),D(0)) for i in (1,3)}
    assert by_farmer=={1:D('-800'),3:D('-600')}
    assert revise_feed_batch(data,ctx(),db)==result
    assert pending_feed_corrections(ctx(2),db)['event_ids']==[]
    assert pending_feed_corrections(ctx(),db)['event_ids']==result['event_ids']
    with pytest.raises(HTTPException) as exc:
        void_feed_sale(a.id,FeedVoidIn(expected_farmer_id=3,expected_sale_total='600.00',reason='test correction'),ctx(),db)
    assert exc.value.status_code==409
    db.rollback()
    send=FeedCorrectionSendIn(event_ids=result['event_ids'])
    assert send_feed_corrections(send,ctx(2),db)['message_count']==0
    assert send_feed_corrections(send,ctx(),db)['message_count']==3
    assert send_feed_corrections(send,ctx(),db)['message_count']==0
    assert pending_feed_corrections(ctx(),db)['event_ids']==[]
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==5
    assert revise_feed_batch(data,ctx(),db)['event_ids']==[]


def test_failed_later_line_rolls_back_first_and_keeps_paid_refunds_guarded(fx513):
    db=fx513
    a,_=sell(db,'v529-rollback-a');b,_=sell(db,'v529-rollback-b',day=DAY+timedelta(days=1))
    c,_=sell(db,'v529-paid-c','CASH',amount='400',day=DAY+timedelta(days=2))
    db.commit()
    body=FeedBatchIn(request_id='v529-batch-rollback-1',changes=[line(a,3),line(b,999)])
    with pytest.raises(HTTPException):
        revise_feed_batch(body,ctx(),db)
    assert db.get(FeedSale,a.id).total_amount==400
    assert db.get(FeedProduct,1).stock_quantity==94
    assert db.query(LedgerEntry).count()==2
    assert db.query(V3Notification).count()==3
    with pytest.raises(HTTPException):
        revise_feed_batch(FeedBatchIn(request_id='v529-paid-locked-001',changes=[line(c,3)]),ctx(),db)
    assert db.get(FeedSale,c.id).total_amount==400
    assert pending_feed_corrections(ctx(),db)['event_ids']==[]


def test_unapproved_collector_edit_remains_unsent(fx513):
    db=fx513
    a,_=sell(db,'v529-pending-collector',notify=False)
    db.commit()
    result=revise_feed_batch(FeedBatchIn(request_id='v529-collector-edit-01',changes=[line(a,3)]),ctx(),db)
    assert result['changed']==1 and result['event_ids']==[]
    assert db.get(FeedSale,a.id).notice_state=='PENDING'
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==0


def test_two_lines_in_one_receipt_reassign_together_and_preserve_historical_rate(fx513):
    from app.schemas import FeedSaleIn
    from app.services.feed_inventory import FeedInventoryService, payload_fingerprint
    db=fx513
    db.add_all([Customer(id=3,dairy_id=1,code='14',name='New farmer'),
        FeedProduct(id=2,dairy_id=1,product_code='F2',product_name='Other feed',unit='BAG',
            stock_quantity=100,purchase_price=100,selling_price=250,average_cost=100)])
    db.commit()
    body=FeedSaleIn(customer_id=1,sale_date=DAY,idempotency_key='v529-multiple-lines',
        items=[{'product_id':1,'quantity':'2'},{'product_id':2,'quantity':'1'}],auto_notify=True)
    sale,_=FeedInventoryService(db,1,1).sell(body.model_dump(),payload_fingerprint(body.model_dump(mode='json')),False)
    db.commit()
    db.get(FeedProduct,1).selling_price=D(300)
    db.commit()
    lines=[]
    for item in sale.items:
        lines.append(dict(sale_id=sale.id,item_id=item.id,expected_farmer_id=1,
            expected_product_id=item.product_id,expected_quantity=str(item.quantity),expected_price=str(item.selling_price),
            expected_sale_total=str(sale.total_amount),farmer_id=3,product_id=item.product_id,
            quantity='3' if item.product_id==1 else '2',expected_catalog_price=str(db.get(FeedProduct,item.product_id).selling_price)))
    result=revise_feed_batch(FeedBatchIn(request_id='v529-multi-line-00001',changes=lines),ctx(),db)
    assert result['changed']==2 and result['message_count']==2
    assert sale.customer_id==3 and sale.total_amount==1100
    assert {i.product_id:i.selling_price for i in sale.items}=={1:D(200),2:D(250)}
    assert db.get(FeedProduct,1).stock_quantity==97 and db.get(FeedProduct,2).stock_quantity==98
    assert sum((e.amount for e in db.query(LedgerEntry).filter_by(customer_id=1)),D(0))==0
    assert sum((e.amount for e in db.query(LedgerEntry).filter_by(customer_id=3)),D(0))==-1100
    assert db.query(V3Notification).count()==1
