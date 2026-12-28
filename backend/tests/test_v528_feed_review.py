"""Collector feed messages remain pending until explicit owner approval."""
from datetime import timedelta
from types import SimpleNamespace
from decimal import Decimal as D
import pytest
from fastapi import HTTPException
from test_v513_feed_accounts import fx513, DAY, sell
from app.models import FeedSale, FeedProduct, LedgerEntry, V3Notification, V3OutboxEvent
from app.schemas import FeedSaleIn
from app.routes import centers
from app.routes.register_tools import (pending_feed_receipts, send_pending_feed_receipts,
    FeedPendingSelection, delete_pending_feed, DeleteFeedReceipt, feed_receipt_status)


def ctx(role, user=1, dairy=1):
    return SimpleNamespace(dairy=SimpleNamespace(id=dairy),user=SimpleNamespace(id=user),
                           membership=SimpleNamespace(role=role))


def test_stale_collector_payload_waits_for_owner_and_replay_never_duplicates(fx513,monkeypatch):
    db=fx513
    monkeypatch.setattr(centers,'require_farmer_access',lambda *a: None)
    body=FeedSaleIn(customer_id=1,sale_date=DAY,idempotency_key='v528-collector-sale',
                    items=[{'product_id':1,'quantity':'2'}],auto_notify=True)
    out=centers.collector_feed_sale(body,ctx('COLLECTOR'),db)
    sale=db.get(FeedSale,out['sale_id'])
    assert sale.notice_state=='PENDING'
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==0
    assert db.get(FeedProduct,1).stock_quantity==D('98')
    assert db.query(LedgerEntry).count()==1
    assert not centers.collector_feed_sale(body,ctx('COLLECTOR'),db)['created']
    queue=pending_feed_receipts(ctx('OWNER'),80,0,db)
    assert queue['count']==1 and queue['rows'][0]['sale_id']==sale.id
    assert pending_feed_receipts(ctx('OWNER',dairy=2),80,0,db)['count']==0
    selection=FeedPendingSelection(sale_ids=[sale.id])
    with pytest.raises(HTTPException) as exc:
        send_pending_feed_receipts(selection,ctx('COLLECTOR'),db)
    assert exc.value.status_code==403
    assert send_pending_feed_receipts(selection,ctx('OWNER'),db)=={'sent':1}
    assert send_pending_feed_receipts(selection,ctx('OWNER'),db)=={'sent':0}
    assert pending_feed_receipts(ctx('OWNER'),80,0,db)['count']==0
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==1
    assert db.query(LedgerEntry).count()==1 and db.get(FeedProduct,1).stock_quantity==D('98')


def test_delete_unsent_receipt_returns_stock_without_message(fx513):
    db=fx513
    sale,_=sell(db,'v528-void-sale',notify=False,day=DAY)
    db.commit()
    receipt=DeleteFeedReceipt(expected_farmer_id=1,expected_sale_total=D('400'))
    delete_pending_feed(sale.id,receipt,ctx('OWNER'),db)
    assert feed_receipt_status(sale.id,ctx('OWNER'),db)['voided']
    assert db.get(FeedProduct,1).stock_quantity==100
    assert pending_feed_receipts(ctx('OWNER'),80,0,db)['count']==0
    assert send_pending_feed_receipts(FeedPendingSelection(sale_ids=[sale.id]),ctx('OWNER'),db)=={'sent':0}
    assert db.query(V3Notification).count()==db.query(V3OutboxEvent).count()==0
