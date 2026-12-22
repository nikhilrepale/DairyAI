"""Atomic replacement of a rate chart over the selected open billing term."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import or_

from ..models import (BillingPeriod, Customer, Dairy, MilkDispatch, MilkRateChart,
                      ScanBatch, ScanRow, V3MilkCollection, V3MilkQualityTest,
                      V3MilkValuation, V3Notification, V3OutboxEvent)
from .ledger import LedgerService
from .rate_charts import RateChartError
from .settlements import term_for


def replace_term_chart(service, values, expected_active_id):
    db, dairy_id = service.db, service.dairy_id
    db.query(Dairy.id).filter_by(id=dairy_id, active=True).with_for_update().one()
    day = values['effective_from']
    start, end = term_for(day)
    purpose, kind = values.get('purpose', 'PURCHASE'), values['milk_type']
    if purpose == 'PURCHASE' and db.query(BillingPeriod.id).filter(
        BillingPeriod.dairy_id == dairy_id, BillingPeriod.status == 'FINALIZED',
        BillingPeriod.start_date <= end, BillingPeriod.end_date >= start,
    ).first():
        raise RateChartError('This billing term is finalized; select an open term')
    active = db.query(MilkRateChart).filter_by(dairy_id=dairy_id, milk_type=kind,
                                               purpose=purpose, status='ACTIVE').all()
    current = next((c for c in active if c.effective_from <= day and
                    (c.effective_to is None or c.effective_to >= day)), None)
    if (current.id if current else None) != expected_active_id:
        raise RateChartError('The active rate chart changed since it was loaded. Refresh and review before saving.')
    future = min((c.effective_from for c in active if c.effective_from > end), default=None)
    until = values.get('effective_to')
    if until is not None and until < end:
        raise RateChartError('The new rate must cover the entire billing term')
    if future:
        until = min(until, future-timedelta(days=1)) if until else future-timedelta(days=1)
    for old in active:
        if old.effective_from <= end and (old.effective_to is None or old.effective_to >= start):
            if old.effective_from < start:
                old.effective_to = start-timedelta(days=1)
            else:
                old.status = 'RETIRED'
    db.flush()
    chart = service.activate(service.create_draft({**values, 'effective_from':start,
                                                    'effective_to':until}).id)
    if purpose == 'SALE':
        sales = db.query(MilkDispatch).filter(
            MilkDispatch.dairy_id == dairy_id, MilkDispatch.milk_type == kind,
            MilkDispatch.dispatch_date.between(start,end), MilkDispatch.voided_at.is_(None)).all()
        for sale in sales:
            sale.rate_per_litre, sale.amount = service.calculate(chart, sale.litres, sale.fat, sale.snf)
            sale.rate_chart_id = chart.id
            sale.version += 1
        return chart
    for entry, quality, valuation in db.query(V3MilkCollection, V3MilkQualityTest, V3MilkValuation).join(
        V3MilkQualityTest, V3MilkQualityTest.collection_id == V3MilkCollection.id).join(
        V3MilkValuation, V3MilkValuation.collection_id == V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id == dairy_id, V3MilkCollection.milk_type == kind,
        V3MilkCollection.collection_date.between(start, end), V3MilkCollection.state == 'PRICED').all():
        valuation.rate_per_litre, valuation.amount = service.calculate(
            chart, entry.quantity_litres, quality.fat, quality.snf)
        valuation.rate_chart_id = chart.id
        entry.version += 1
    # Legacy approved scan entries have their own ledger; post the delta, never double-credit.
    rows = db.query(ScanRow).join(ScanBatch).filter(
        ScanRow.dairy_id == dairy_id, ScanRow.approved.is_(True),
        ScanBatch.kind.in_(['milk','MILK_REGISTER']),
        ScanRow.collection_date.between(start,end),
        or_(ScanRow.milk_type == kind, ScanRow.milk_type.is_(None) if kind == 'cow' else False)).all()
    ledger = LedgerService(db,dairy_id)
    for row in rows:
        rate, amount = service.calculate(chart, Decimal(str(row.quantity)),
                                         Decimal(str(row.fat)), Decimal(str(row.snf)))
        previous = Decimal(str(row.calculated_amount if row.calculated_amount is not None else row.amount or 0))
        if amount != previous:
            ledger.post(row.customer_id, 'milk_correction', amount-previous,
                        'Milk term rate revised', f'milk-rate-{chart.id}-row-{row.id}', row.collection_date)
        row.rate_chart_id, row.rate_per_litre, row.calculated_amount, row.amount = chart.id, rate, amount, amount
    try:
        standard, _ = service.calculate(chart, Decimal('1'), Decimal('3.5'), Decimal('8.5'))
        detail = f'FAT 3.5 / SNF 8.5: ₹{standard:.2f}/लि.'
    except RateChartError:
        detail = 'FAT 3.5 / SNF 8.5: दरपत्रकात उपलब्ध नाही.'
    message = f'{day.strftime("%d/%m/%Y")} नवीन {"गाय" if kind=="cow" else "म्हैस"} दूध दर. {detail} कालावधी {start:%d/%m/%Y} ते {end:%d/%m/%Y}.'
    notices = [V3Notification(dairy_id=dairy_id, farmer_id=fid, kind='RATE_CHANGED',
               title='दूध दर बदलला', message=message)
               for (fid,) in db.query(Customer.id).filter_by(dairy_id=dairy_id, active=True).all()]
    db.add_all(notices)
    db.flush()
    db.add_all([V3OutboxEvent(dairy_id=dairy_id, notification_id=n.id, event_type='RATE_CHANGED') for n in notices])
    return chart
