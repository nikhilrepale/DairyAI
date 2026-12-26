"""Read-only historical register warnings; never change or reject submitted records."""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from sqlalchemy import and_, func
from ..models import (V3MilkCollection, V3MilkQualityTest, Customer, MilkDispatch,
                      FeedSale, FeedSaleItem, FeedProduct)
from .quantity_alerts import THRESHOLD_LITRES


def quality_warnings(fat, snf):
    return [field for field, value, lo, hi in
            [('fat', fat, 2, 10), ('snf', snf, 6, 12)]
            if value is not None and value > 0 and not lo <= value <= hi]


def milk_warnings(db, did, start, end):
    rows = db.query(V3MilkCollection.id, V3MilkCollection.collection_date,
                    V3MilkCollection.farmer_id, V3MilkCollection.milk_type,
                    V3MilkCollection.shift, V3MilkCollection.quantity_litres,
                    V3MilkCollection.delivery_state, V3MilkQualityTest.fat,
                    V3MilkQualityTest.snf, Customer.code, Customer.name).join(
        Customer, and_(Customer.id == V3MilkCollection.farmer_id, Customer.dairy_id == did)
    ).outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                       V3MilkQualityTest.dairy_id == did)).filter(
        V3MilkCollection.dairy_id == did, V3MilkCollection.state.in_(['RECEIVED', 'PRICED']),
        V3MilkCollection.collection_date.between(start-timedelta(days=3), end)).all()
    history = defaultdict(list)
    for r in rows:
        if r.delivery_state == 'SENT':
            history[(r.farmer_id, r.milk_type, r.shift, r.collection_date)].append(r.quantity_litres)
    answer = []
    for r in rows:
        if r.collection_date < start:
            continue
        key = (r.farmer_id, r.milk_type, r.shift)
        past = [v for days in (1, 2, 3) for v in history.get((*key, r.collection_date-timedelta(days=days)), [])]
        baseline = (sum(past)/3).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP) if len(past)==3 else None
        fields = quality_warnings(r.fat, r.snf)
        if r.quantity_litres > 200 or (baseline is not None and abs(r.quantity_litres-baseline) >= THRESHOLD_LITRES):
            fields.append('litres')
        if fields:
            answer.append(dict(id=r.id, date=r.collection_date.isoformat(), shift=r.shift,
                farmer_id=r.farmer_id, name=r.name, code=r.code, quantity=str(r.quantity_litres),
                baseline=str(baseline) if baseline is not None else None, fields=fields))
    return answer


def _historical_warnings(query, day, identity, keys, start, end, row_converter):
    """At most two SQL reads. Keep just five earlier values per identity before the range."""
    # Order by stable identity as in the existing quantity-warning advisory.
    ranked = query.filter(day < start).add_columns(
        func.row_number().over(partition_by=keys, order_by=(day.desc(), identity.desc())).label('rn')
    ).subquery()
    prior = query.session.query(ranked).filter(ranked.c.rn <= 5).all()
    current = query.filter(day.between(start, end)).order_by(day, identity).all()
    history = defaultdict(list)
    for raw in sorted(prior, key=lambda r: (r.day, r.id)):
        row = row_converter(raw)
        history[row['key']].append(row['quantity'])
    result = []
    pending = []
    last_day = None
    for raw in current:
        r = row_converter(raw)
        key, date, qty = r['key'], r['day'], r['quantity']
        if date != last_day:
            for k, v in pending:
                history[k] = (history[k] + [v])[-5:]
            pending = []
            last_day = date
        # Use strictly earlier days (not earlier entries on the same day).
        previous = history[key]
        nums = sorted(v for v in previous[-5:] if v and v > 0)
        baseline = nums[len(nums)//2] if nums else None
        if (baseline is not None and qty >= baseline*3 and qty-baseline >= 5) or (r.get('unit') == 'BAG' and qty >= 100):
            r['fields'].append('quantity')
        if r['fields']:
            result.append({k:v for k,v in r.items() if k not in ('key','day')} |
                          {'date':date.isoformat(), 'quantity':str(qty), 'baseline':str(baseline) if baseline is not None else None})
        # Append a day's values only after *all* rows on that day are evaluated.
        pending.append((key, qty))
    return result


def sale_warnings(db, did, start, end):
    q = db.query(MilkDispatch.id.label('id'), MilkDispatch.dispatch_date.label('day'),
                 MilkDispatch.buyer.label('buyer'), MilkDispatch.milk_type.label('milk_type'),
                 MilkDispatch.shift.label('shift'), MilkDispatch.litres.label('quantity'),
                 MilkDispatch.fat.label('fat'), MilkDispatch.snf.label('snf')).filter(
        MilkDispatch.dairy_id == did, MilkDispatch.voided_at.is_(None))
    return _historical_warnings(q, MilkDispatch.dispatch_date, MilkDispatch.id,
        [MilkDispatch.buyer, MilkDispatch.milk_type], start, end, lambda r: dict(
            id=r.id, day=r.day, key=(r.buyer,r.milk_type), name=r.buyer, shift=r.shift,
            quantity=r.quantity, fields=quality_warnings(r.fat,r.snf)))


def feed_warnings(db, did, start, end):
    q = db.query(FeedSaleItem.id.label('id'), FeedSale.sale_date.label('day'),
                 FeedSale.customer_id.label('farmer_id'), FeedSaleItem.product_id.label('product_id'),
                 FeedSaleItem.quantity.label('quantity'), Customer.name.label('name'),
                 Customer.code.label('code'), FeedProduct.unit.label('unit')).join(
        FeedSale, and_(FeedSale.id == FeedSaleItem.sale_id, FeedSale.dairy_id == did)).join(
        Customer, and_(Customer.id == FeedSale.customer_id, Customer.dairy_id == did)).join(
        FeedProduct, and_(FeedProduct.id == FeedSaleItem.product_id, FeedProduct.dairy_id == did)).filter(
        FeedSaleItem.dairy_id == did, FeedSale.voided_at.is_(None))
    return _historical_warnings(q, FeedSale.sale_date, FeedSaleItem.id,
        [FeedSale.customer_id, FeedSaleItem.product_id], start, end, lambda r: dict(
            id=r.id, day=r.day, key=(r.farmer_id,r.product_id), farmer_id=r.farmer_id,
            name=r.name, code=r.code, quantity=r.quantity, unit=r.unit, fields=[]))
