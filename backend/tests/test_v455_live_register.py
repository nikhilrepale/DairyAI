"""Live register is bounded, scoped, and read-only; feed search uses farmer ID."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

from test_v429_production import env, configure_test_rates


def test_live_register_totals_include_more_than_visible_rows(env):
    client, tokens, ids, foreign, _, centre, session, _ = env
    configure_test_rates(session, ids[0])
    day = date.today().isoformat()
    base = {'center_id': centre, 'collection_date': day, 'shift': 'morning',
            'quantity_litres': '2.5', 'fat': '3.5', 'snf': '8.5',
            'submission_mode':'REVIEW','payload_schema_version':2}
    entries = [{**base, 'roll': str(i + 1), 'expected_farmer_id': ids[i],
                'client_request_id': str(uuid4())} for i in range(10)]
    entries.append({**entries[0], 'shift': 'evening', 'client_request_id': str(uuid4())})
    response = client.post('/api/v3/owner/workflow/manual/batch',
                           headers=tokens['OWNER'], json={'entries': entries})
    assert response.status_code == 200 and response.json()['confirmed'] == 11, response.text
    path = f'/api/v3/owner/workflow/register-recent?collection_date={day}&center_id={centre}'
    response = client.get(path + '&shift=morning', headers=tokens['OWNER'])
    assert response.status_code == 200, response.text
    ledger = response.json()
    assert len(ledger['rows']) == 8
    assert ledger['count'] == 10 and Decimal(ledger['litres']) == Decimal('25')
    assert ledger['priced_count'] == 10 and Decimal(ledger['priced_amount']) == 1000
    assert ledger['rows'][0]['request_id'] == entries[9]['client_request_id']
    assert ledger['rows'][0]['fat'] == '3.500'
    assert client.get(path + '&shift=evening', headers=tokens['OWNER']).json()['count'] == 1
    assert client.get(path + '&shift=morning', headers=tokens['OWNER2']).status_code == 404
    assert client.get(path + '&shift=morning', headers=tokens['COLLECTOR']).status_code == 403


def test_feed_filter_distinguishes_shared_rolls_and_tenants(env):
    client, tokens, ids, foreign, _, centre, session, _ = env
    from app.models import Customer, DairyCenter, FeedProduct, FeedSale, FeedSaleItem, User
    day = date.today()
    with session() as db:
        dairy_id = db.get(Customer, ids[0]).dairy_id
        other_centre = DairyCenter(dairy_id=dairy_id, code='C2', name='Centre 2')
        db.add(other_centre)
        db.flush()
        duplicate_roll = Customer(dairy_id=dairy_id, center_id=other_centre.id,
                                  name='Other centre farmer', code='1')
        db.add(duplicate_roll)
        product = FeedProduct(dairy_id=dairy_id, product_name='Kandi', product_code='K1',
                              unit='BAG', selling_price=Decimal('100'), purchase_price=Decimal('80'))
        db.add(product)
        db.flush()
        owner_id = db.query(User.id).filter(User.email == 'OWNER@example.invalid').scalar()
        duplicate_id = duplicate_roll.id
        for customer_id in [ids[0], duplicate_id]:
            sale = FeedSale(dairy_id=dairy_id, customer_id=customer_id, sale_date=day,
                            total_amount=Decimal('100'), idempotency_key=str(uuid4()), payload_hash='fixture',
                            created_by=owner_id)
            db.add(sale)
            db.flush()
            db.add(FeedSaleItem(dairy_id=dairy_id, sale_id=sale.id, product_id=product.id,
                                quantity=Decimal('1'), selling_price=Decimal('100'),
                                purchase_cost=Decimal('80'), line_total=Decimal('100')))
        db.commit()
    path = f'/api/v3/owner/term-ledger/feed?start={day}&end={day}'
    result = client.get(path, headers=tokens['OWNER'])
    assert result.status_code == 200, result.text
    assert len(result.json()['rows']) == 2
    assert len({row['client_request_id'] for row in result.json()['rows']}) == 2
    assert all(row['client_request_id'] for row in result.json()['rows'])
    for farmer_id in [ids[0], duplicate_id]:
        rows = client.get(path + f'&farmer_id={farmer_id}', headers=tokens['OWNER']).json()['rows']
        assert [row['farmer_id'] for row in rows] == [farmer_id]
    assert not client.get(path + f'&farmer_id={foreign}', headers=tokens['OWNER']).json()['rows']
    assert not client.get(path + f'&farmer_id={ids[0]}', headers=tokens['OWNER2']).json()['rows']
