"""Milk buyer directory and daily spread remain tenant-scoped and truthful."""
from datetime import date, datetime, timezone
from decimal import Decimal

from test_v332_staff_rebate_milk import setup  # noqa: F401
from app.models import Dairy, MilkDispatch, ScanBatch, ScanRow


def test_buyer_directory_distinct_historical_and_tenant_isolated(setup):
    client, auth, make, fid, uid, did = setup
    with make() as db:
        other = Dairy(dairy_code='V464-OTHER', name='Other', active=True)
        db.add(other)
        db.flush()
        for dairy, buyer, day, voided in [
            (did, 'Older Buyer', date(2026, 1, 1), False),
            (did, 'Repeat', date(2026, 12, 19), False),
            (did, 'Repeat', date(2026, 12, 20), False),
            (did, 'Cancelled', date(2026, 12, 21), True),
            (did, '   ', date(2026, 12, 21), False),
            (other.id, 'Private buyer', date(2026, 12, 22), False),
        ]:
            db.add(MilkDispatch(dairy_id=dairy, buyer=buyer, dispatch_date=day,
                               litres=10, amount=450,
                               voided_at=datetime.now(timezone.utc) if voided else None))
        db.commit()
    response = client.get('/api/v2/milk-sales/buyers', headers=auth)
    assert response.status_code == 200, response.text
    assert response.json()['buyers'] == ['Repeat', 'Older Buyer']


def test_margin_positive_negative_void_and_pending(setup, monkeypatch):
    client, auth, make, fid, uid, did = setup
    day = date(2026, 12, 12)
    with make() as db:
        batch = ScanBatch(dairy_id=did, kind='milk')
        db.add(batch)
        db.flush()
        purchase = ScanRow(dairy_id=did, batch_id=batch.id, customer_id=fid,
                           approved=True, collection_date=day, session='morning',
                           milk_type='cow', quantity=10, calculated_amount=400)
        sale = MilkDispatch(dairy_id=did, dispatch_date=day, buyer='Buyer',
                            litres=10, amount=580, approval_status='APPROVED')
        db.add_all([purchase, sale])
        db.commit()
        purchase_id, sale_id = purchase.id, sale.id

    def summary():
        response = client.get('/api/v2/owner-summary', headers=auth, params={'day': day.isoformat()})
        assert response.status_code == 200, response.text
        return response.json()

    assert Decimal(summary()['milk_margin']) == Decimal('180.00')
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:day)
    deletion = client.delete(f'/api/v2/milk-sales/{sale_id}?expected_version=1', headers=auth)
    assert deletion.status_code == 200, deletion.text
    assert summary()['milk_margin'] is None
    with make() as db:
        db.get(ScanRow, purchase_id).calculated_amount = None
        db.commit()
    pending = summary()
    assert pending['pending_prices'] == 1
    assert pending['milk_margin'] is None
