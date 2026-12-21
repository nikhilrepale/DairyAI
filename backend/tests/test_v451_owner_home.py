"""Owner home amounts and alerts use live, dairy-scoped records."""
from datetime import date, datetime, timezone
from decimal import Decimal

from test_v332_staff_rebate_milk import setup  # noqa: F401
from app.models import Customer, Dairy, FeedProduct, FeedSale, FeedSaleItem, V3MilkCollection


def test_summary_empty_dairy(setup):
    client, auth, *_ = setup
    response = client.get('/api/v2/owner-summary?day=2026-12-21', headers=auth)
    assert response.status_code == 200, response.text
    summary = response.json()
    assert Decimal(summary['feed_sales_amount']) == 0
    assert summary['feed_sales_quantities'] == []
    assert summary['low_stock_count'] == summary['pending_review_count'] == 0


def test_summary_dairy_scope_receipts_units_and_review_counts(setup):
    client, auth, make, fid, uid, did = setup
    day = date(2026, 12, 21)
    yesterday = date(2026, 12, 20)
    with make() as db:
        other = Dairy(dairy_code='OTHER', name='Other Dairy', active=True)
        db.add(other)
        db.flush()
        other_farmer = Customer(dairy_id=other.id, name='Other dairy farmer', code='101', active=True)
        db.add(other_farmer)
        db.flush()

        def product(dairy_id, code, unit, stock, threshold, active=True):
            obj = FeedProduct(dairy_id=dairy_id, product_name=code, product_code=code,
                              unit=unit, stock_quantity=stock, low_stock_threshold=threshold,
                              active=active)
            db.add(obj)
            db.flush()
            return obj

        bags = product(did, 'Kandi', 'BAG', 10, 3)
        kg = product(did, 'Hira', 'KG', 5, 5)
        inactive = product(did, 'Old', 'BAG', 0, 4, active=False)
        other_product = product(other.id, 'Other', 'BAG', 0, 5)

        def receipt(dairy_id, farmer_id, receipt_day, key, lines, voided=False):
            total = sum(Decimal(str(qty)) * Decimal(str(rate)) for _, qty, rate in lines)
            sale = FeedSale(dairy_id=dairy_id, customer_id=farmer_id,
                            sale_date=receipt_day, total_amount=total,
                            idempotency_key=key, payload_hash='0' * 64, created_by=uid,
                            voided_at=datetime.now(timezone.utc) if voided else None)
            db.add(sale)
            db.flush()
            for item, qty, rate in lines:
                db.add(FeedSaleItem(dairy_id=dairy_id, sale_id=sale.id, product_id=item.id,
                                    quantity=qty, selling_price=rate, purchase_cost=0,
                                    line_total=Decimal(str(qty)) * Decimal(str(rate))))

        receipt(did, fid, day, 'one', [(bags, 2, 1200), (kg, 2.5, 40)])
        receipt(did, fid, day, 'two', [(inactive, 1, 500), (kg, 1.25, 40)])
        receipt(did, fid, day, 'voided', [(bags, 20, 1200)], voided=True)
        receipt(did, fid, yesterday, 'prior', [(bags, 50, 1200)])
        receipt(other.id, other_farmer.id, day, 'other', [(other_product, 99, 1200)])

        for dairy, farmer, d, shift, state, delivery, key in [
            (did, fid, yesterday, 'morning', 'RECEIVED', 'CHECK', 'old-check'),
            (did, fid, yesterday, 'evening', 'PRICED', 'READY', 'old-ready'),
            (did, fid, day, 'morning', 'PRICED', 'CHECK', 'today-check'),
            (did, fid, day, 'evening', 'PRICED', 'SENT', 'sent'),
            (other.id, other_farmer.id, day, 'morning', 'RECEIVED', 'CHECK', 'other-check'),
        ]:
            db.add(V3MilkCollection(dairy_id=dairy, farmer_id=farmer, collector_id=uid,
                                    collection_date=d, shift=shift, milk_type='cow',
                                    quantity_litres=1, state=state, delivery_state=delivery,
                                    client_request_id=key))
        db.commit()

    response = client.get('/api/v2/owner-summary?day=2026-12-21', headers=auth)
    assert response.status_code == 200, response.text
    summary = response.json()
    assert Decimal(summary['feed_sales_amount']) == Decimal('3050.00')
    assert {r['unit']: Decimal(r['quantity']) for r in summary['feed_sales_quantities']} == {
        'BAG': Decimal('3'), 'KG': Decimal('3.75')}
    assert summary['low_stock_count'] == 1
    assert summary['pending_review_count'] == 3
    check = client.get('/api/v3/owner/workflow/pending-entries', headers=auth)
    assert check.status_code == 200, check.text
    assert check.json()['total_pending'] == summary['pending_review_count']
    stock = client.get('/api/feed/dashboard', headers=auth)
    assert stock.status_code == 200, stock.text
    assert len(stock.json()['low_stock_alerts']) == summary['low_stock_count']
