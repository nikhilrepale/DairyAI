"""Staging-free fault injection against actual route transactions and receipts."""
from uuid import uuid4
from datetime import date

import pytest

# The current fixture uses SQLite, synthetic users and real database transactions.
from test_v429_production import env, item


@pytest.mark.parametrize('after_commit',[False,True])
def test_milk_commit_boundary_503_then_same_id(env, monkeypatch, after_commit):
    client,tokens,ids,_,_,_,session,engine=env
    from sqlalchemy import event
    from fastapi import HTTPException
    from app.database import MeasuredSession
    from app.models import V3MilkCollection,V3Notification,V3OutboxEvent

    # SQLite's legacy driver does not automatically BEGIN for reads/SAVEPOINT.
    # Explicitly begin the outer transaction during this SQLite-only test so
    # rollback before COMMIT exercises the same boundary as PostgreSQL.
    def begin(conn):
        conn.exec_driver_sql('BEGIN')
    if engine.dialect.name == 'sqlite':
        event.listen(engine,'begin',begin)
    payload={'entries':[item(ids[0]),item(ids[1])]}
    original=MeasuredSession.commit
    failed=False
    def injected(self):
        nonlocal failed
        if not failed:
            failed=True
            if after_commit:original(self)
            raise HTTPException(503,'Injected temporary failure',headers={'Retry-After':'3'})
        return original(self)
    try:
        with monkeypatch.context() as patch:
            patch.setattr(MeasuredSession,'commit',injected)
            first=client.post('/api/v3/collector/collections/batch?include_dispositions=true',
                              headers=tokens['COLLECTOR'],json=payload)
        assert first.status_code==503,first.text
        assert failed
        with session() as db:
            assert db.query(V3MilkCollection).count()==(2 if after_commit else 0)
            # v462+ collector writes remain provisional until owner approval.
            assert db.query(V3Notification).count()==0
        retry=client.post('/api/v3/collector/collections/batch?include_dispositions=true',
                          headers=tokens['COLLECTOR'],json=payload)
        assert retry.status_code==200,retry.text
        assert retry.json()['confirmed']==2
        assert retry.json()['dispositions']['replayed' if after_commit else 'inserted']==2
        repeat=client.post('/api/v3/collector/collections/batch?include_dispositions=true',
                           headers=tokens['COLLECTOR'],json=payload)
        assert repeat.json()['dispositions']['replayed']==2
        with session() as db:
            assert db.query(V3MilkCollection).count()==2
            assert db.query(V3Notification).count()==0
            assert db.query(V3OutboxEvent).count()==0
    finally:
        if engine.dialect.name == 'sqlite':
            event.remove(engine,'begin',begin)


def test_feed_partial_commit_replay_preserves_stock_ledger_outbox(env,monkeypatch):
    client,tokens,ids,_,_,_,session,_=env
    from fastapi import HTTPException
    from app.database import MeasuredSession
    from app.models import FeedProduct,FeedSale,LedgerEntry,V3Notification,V3OutboxEvent
    with session() as db:
        product=FeedProduct(dairy_id=1,product_name='Test Feed',product_code='V436',
                           category='Feed',unit='BAG',purchase_price=100,selling_price=150,
                           stock_quantity=10,average_cost=100,low_stock_threshold=2,active=True)
        db.add(product);db.commit();pid=product.id
    sales=[{'customer_id':fid,'sale_date':date.today().isoformat(),'idempotency_key':str(uuid4()),
            'items':[{'product_id':pid,'quantity':'2'}]} for fid in ids[:2]]
    payload={'sales':sales}
    original=MeasuredSession.commit
    failed=False
    def injected(self):
        nonlocal failed
        original(self)
        if not failed:
            failed=True
            raise HTTPException(503,'Injected lost acknowledgement')
    url='/api/v3/collector/feed-sales/batch'
    with monkeypatch.context() as patch:
        patch.setattr(MeasuredSession,'commit',injected)
        first=client.post(url,headers=tokens['COLLECTOR'],json=payload)
    assert first.status_code==200,first.text
    assert first.json()['confirmed']==1
    assert first.json()['results'][0]['status_code']==503
    retry=client.post(url,headers=tokens['COLLECTOR'],json=payload)
    assert retry.status_code==200,retry.text
    assert retry.json()['confirmed']==2
    assert all(not row['created'] for row in retry.json()['results'])
    with session() as db:
        assert db.query(FeedSale).count()==2
        assert str(db.get(FeedProduct,pid).stock_quantity)=='6.000'
        assert db.query(LedgerEntry).filter_by(entry_type='feed_debit').count()==2
        assert db.query(V3Notification).filter_by(kind='FEED_SALE').count()==0
        assert db.query(V3OutboxEvent).count()==0
    selection={'start':sales[0]['sale_date'],'end':sales[0]['sale_date']}
    sent=client.post('/api/v3/register/feed/send',headers=tokens['OWNER'],json=selection)
    assert sent.status_code==200,sent.text
    assert sent.json()['sent']==2
    assert client.post('/api/v3/register/feed/send',headers=tokens['OWNER'],json=selection).json()['sent']==0
    with session() as db:
        assert db.query(V3Notification).filter_by(kind='FEED_SALE').count()==2
        assert db.query(V3OutboxEvent).count()==2
