"""V359: collector register combines shift milk and date-wide center-scoped feed sales."""
from uuid import uuid4
from test_ecosystem_flow import env, setup, collect


def _sale(env, auth, farmer, product, date='2026-11-08'):
    return env.post('/api/v3/collector/feed-sales', headers=auth, json={
        'customer_id': farmer, 'sale_date': date, 'idempotency_key': str(uuid4()),
        'items': [{'product_id': product, 'quantity': '2'}]})


def test_collector_daily_register_includes_milk_and_feed_in_both_shift_views(env):
    owner, users, farmer, other = setup(env)
    from app.database import SessionLocal
    from app.models import FeedProduct
    with SessionLocal() as db:
        product = FeedProduct(dairy_id=1, product_name='कापूस पेंड', product_code='CP-359',
            category='Feed', unit='KG', purchase_price=25, selling_price=35,
            stock_quantity=100, average_cost=25, low_stock_threshold=10, active=True)
        db.add(product); db.commit(); product_id = product.id

    milk = collect(env, users['COLLECTOR'], farmer, 'morning', qty='8.5')
    assert milk.status_code == 201, milk.text
    sold = _sale(env, users['COLLECTOR'], farmer, product_id)
    assert sold.status_code == 201, sold.text

    morning = env.get('/api/v3/collector/shift/progress?collection_date=2026-11-08&shift=morning',
        headers=users['COLLECTOR'])
    assert morning.status_code == 200, morning.text
    farmer_row = next(f for f in morning.json()['farmers'] if f['farmer_id'] == farmer)
    assert len(farmer_row['entries']) == 1
    assert farmer_row['entries'][0]['litres'] == '8.500'
    assert farmer_row['entries'][0]['created_at']
    assert len(farmer_row['feed_sales']) == 1
    receipt = farmer_row['feed_sales'][0]
    assert receipt['total_amount'] == '70.00'
    assert receipt['items'][0]['product_name'] == 'कापूस पेंड'
    assert receipt['items'][0]['quantity'] == '2.000'

    # Feed sales have no shift; they display as full-day activity in either shift.
    evening = env.get('/api/v3/collector/shift/progress?collection_date=2026-11-08&shift=evening',
        headers=users['COLLECTOR'])
    assert evening.status_code == 200, evening.text
    evening_farmer = next(f for f in evening.json()['farmers'] if f['farmer_id'] == farmer)
    assert evening_farmer['entries'] == []
    assert len(evening_farmer['feed_sales']) == 1

    past = env.get('/api/v3/collector/shift/progress?collection_date=2026-11-07&shift=morning',
        headers=users['COLLECTOR'])
    assert past.status_code == 200
    assert not any(f['feed_sales'] for f in past.json()['farmers'])


def test_collector_register_does_not_leak_other_center_feed_sales(env):
    owner, users, farmer, other = setup(env)
    from app.database import SessionLocal
    from app.models import FeedProduct
    with SessionLocal() as db:
        product = FeedProduct(dairy_id=1, product_name='मका', product_code='M-359',
            category='Feed', unit='KG', purchase_price=20, selling_price=30,
            stock_quantity=100, average_cost=20, low_stock_threshold=5, active=True)
        db.add(product);db.commit(); pid=product.id
    another_center = env.post('/api/v3/centers', headers=owner,
        json={'code':'C2','name':'Other Centre'})
    assert another_center.status_code == 201, another_center.text
    moved = env.put(f'/api/v3/centers/{another_center.json()["id"]}/farmers/{other}',
        headers=owner)
    assert moved.status_code == 200, moved.text
    sale = env.post('/api/feed/sales',headers=owner,json={
        'customer_id': other, 'sale_date':'2026-11-08','idempotency_key':str(uuid4()),
        'items':[{'product_id':pid,'quantity':'1'}]})
    assert sale.status_code == 201,sale.text
    progress=env.get('/api/v3/collector/shift/progress?collection_date=2026-11-08&shift=morning',
        headers=users['COLLECTOR'])
    assert progress.status_code == 200,progress.text
    assert all(x['farmer_id']!=other for x in progress.json()['farmers'])
    assert all(not x['feed_sales'] for x in progress.json()['farmers'])
