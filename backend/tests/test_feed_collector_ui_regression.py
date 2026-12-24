"""Cattle-feed API regression: per-farmer ledger, notifications and permissions."""
from uuid import uuid4

from test_ecosystem_flow import env, setup


def test_collector_feed_purchase_updates_farmer_and_retries_without_duplicates(env):
    owner, actors, farmer, other = setup(env)
    from app.database import SessionLocal
    from app.models import FeedProduct, FeedSale, LedgerEntry, V3Notification, V3OutboxEvent

    with SessionLocal() as db:
        product = FeedProduct(dairy_id=1, product_name='कापूस पेंड', product_code='COTTON',
            category='Feed', unit='BAG', purchase_price=100, selling_price=150,
            stock_quantity=10, average_cost=100, low_stock_threshold=2, active=True)
        db.add(product)
        db.commit()
        pid = product.id

    catalog = env.get('/api/v3/collector/feed-products',headers=actors['COLLECTOR'])
    assert catalog.status_code == 200, catalog.text
    assert any(p['id'] == pid and p['price'] == '150.00' for p in catalog.json()['products'])

    payload = {'customer_id':farmer,'sale_date':'2026-11-08',
               'idempotency_key':str(uuid4()), 'items':[{'product_id':pid,'quantity':'2'}]}
    first = env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=payload)
    assert first.status_code == 201,first.text
    assert first.json()['created'] is True
    assert first.json()['total_amount'] == '300.00'
    repeated = env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=payload)
    assert repeated.status_code == 201 and repeated.json()['created'] is False
    assert repeated.json()['sale_id'] == first.json()['sale_id']

    with SessionLocal() as db:
        assert db.query(V3Notification).filter_by(farmer_id=farmer,kind='FEED_SALE').count() == 0
    selection={'start':payload['sale_date'],'end':payload['sale_date'],'sale_id':first.json()['sale_id']}
    assert env.post('/api/v3/register/feed/send',headers=actors['COLLECTOR'],json=selection).status_code == 403
    sent=env.post('/api/v3/register/feed/send',headers=owner,json=selection)
    assert sent.status_code == 200 and sent.json()['sent'] == 1
    assert env.post('/api/v3/register/feed/send',headers=owner,json=selection).json()['sent'] == 0

    with SessionLocal() as db:
        assert db.query(FeedSale).count() == 1
        assert str(db.get(FeedProduct,pid).stock_quantity) == '8.000'
        assert db.query(LedgerEntry).filter_by(customer_id=farmer,entry_type='feed_debit').count() == 1
        notes = db.query(V3Notification).filter_by(farmer_id=farmer,kind='FEED_SALE').all()
        assert len(notes) == 1
        assert '300.00' in notes[0].message
        assert db.query(V3OutboxEvent).filter_by(notification_id=notes[0].id).count() == 1
        notification_id=notes[0].id

    inbox = env.get('/api/v3/notifications',headers=actors['FARMER'])
    assert inbox.status_code == 200,inbox.text
    # Notification created at current time; the financial sale date may be historical.
    assert any(n['id'] == notification_id for n in inbox.json()['notifications'])
    detail = env.get(f'/api/v3/notifications/{notification_id}/entry',headers=actors['FARMER'])
    assert detail.status_code == 200,detail.text
    assert detail.json()['feed_sale']['total_amount'] == '300.00'

    changed = dict(payload)
    changed['items']=[{'product_id':pid,'quantity':'3'}]
    collision = env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=changed)
    assert collision.status_code == 409
    blocked = env.post('/api/v3/collector/feed-sales',headers=actors['FARMER'],json=payload)
    assert blocked.status_code == 403

    too_much = dict(payload,idempotency_key=str(uuid4()),items=[{'product_id':pid,'quantity':'99'}])
    stock = env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=too_much)
    assert stock.status_code == 409

    with SessionLocal() as db:
        assert db.query(FeedSale).count() == 1
        assert db.query(V3Notification).filter_by(farmer_id=farmer,kind='FEED_SALE').count() == 1
