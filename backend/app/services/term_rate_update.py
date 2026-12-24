"""Atomic replacement of a rate chart over the selected open billing term."""
from datetime import timedelta
from types import SimpleNamespace
from decimal import Decimal
from sqlalchemy import or_

from ..models import (BillingPeriod, Customer, Dairy, MilkDispatch, MilkRateChart,
                      ScanBatch, ScanRow, V3MilkCollection, V3MilkQualityTest, FarmerBakshisRule,
                      V3MilkValuation, V3Notification, V3OutboxEvent)
from .ledger import LedgerService
from .rate_charts import RateChartError
from .settlements import term_for, cash, dec
from .bakshis import quote, dairy_rule
from .milk_display import farmer_milk_message
from .bill_presentation import farmer_milk_line
from .audit import record_audit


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
            MilkDispatch.dispatch_date.between(start,end), MilkDispatch.voided_at.is_(None)).with_for_update().all()
        for sale in sales:
            before = {'chart_id':sale.rate_chart_id, 'rate':str(sale.rate_per_litre),
                      'amount':str(sale.amount), 'approval_status':sale.approval_status,
                      'approved_by':sale.approved_by}
            rate, amount = service.calculate(chart, sale.litres, sale.fat, sale.snf)
            changed = rate != sale.rate_per_litre or amount != sale.amount
            sale.rate_per_litre, sale.amount, sale.rate_chart_id = rate, amount, chart.id
            sale.version += 1
            if changed and sale.approval_status in ('APPROVED', 'LEGACY'):
                sale.approval_status, sale.approved_by, sale.approved_at = 'PENDING', None, None
                sale.review_note = None
            if changed:
                record_audit(db,dairy_id,service.user_id,'milk_sale_rate_corrected','milk_dispatch',sale.id,
                    {'version':sale.version,'before':before,'after':{'chart_id':chart.id,'rate':str(rate),
                    'amount':str(amount),'approval_status':sale.approval_status}})
        return chart
    for entry, quality, valuation in db.query(V3MilkCollection, V3MilkQualityTest, V3MilkValuation).join(
        V3MilkQualityTest, V3MilkQualityTest.collection_id == V3MilkCollection.id).join(
        V3MilkValuation, V3MilkValuation.collection_id == V3MilkCollection.id).filter(
        V3MilkCollection.dairy_id == dairy_id, V3MilkCollection.milk_type == kind,
        V3MilkCollection.collection_date.between(start, end), V3MilkCollection.state == 'PRICED').all():
        old_rate, old_amount = valuation.rate_per_litre, valuation.amount
        common={'litres':str(entry.quantity_litres),'fat':str(quality.fat),'snf':str(quality.snf)}
        before={**common,'rate':str(old_rate),'amount':str(old_amount),'bakshis_withheld':str(valuation.bakshis_withheld or 0),
                'bakshis_rate':str(valuation.bakshis_rate) if valuation.bakshis_rate is not None else None}
        base, _ = service.calculate(chart, entry.quantity_litres, quality.fat, quality.snf)
        rate, amount, meta = quote(db, entry, base, entry.quantity_litres, valuation)
        valuation.rate_per_litre, valuation.amount = rate, amount
        for key, value in meta.items():
            setattr(valuation, key, value)
        valuation.rate_chart_id = chart.id
        entry.version += 1
        after={**common,'rate':str(rate),'amount':str(amount),'bakshis_withheld':str(valuation.bakshis_withheld or 0),
               'bakshis_rate':str(valuation.bakshis_rate) if valuation.bakshis_rate is not None else None}
        shown_before,shown_after=farmer_milk_line(before),farmer_milk_line(after)
        if entry.delivery_state == 'SENT' and any(dec(shown_before[k])!=dec(shown_after[k]) for k in ('rate','amount')):
            message = 'सुधारित: '+farmer_milk_message(db,dairy_id,entry.farmer_id,entry.collection_date,entry.shift,entry.milk_type,entry.quantity_litres,quality.fat,quality.snf,rate,amount,valuation.bakshis_withheld,valuation.bakshis_rate)
            note = V3Notification(dairy_id=dairy_id, farmer_id=entry.farmer_id, collection_id=entry.id,
                    kind=f'MILK_CORRECTED_V{entry.version}', title='दूध दर दुरुस्ती', message=message)
            db.add(note); db.flush()
            db.add(V3OutboxEvent(dairy_id=dairy_id, notification_id=note.id, event_type=note.kind))
            common = {'litres':str(entry.quantity_litres),'fat':str(quality.fat),'snf':str(quality.snf)}
            record_audit(db,dairy_id,service.user_id,'milk_rate_corrected_for_bakshis','v3_milk_collection',entry.id,
                {'version':entry.version,'reason':'दूध दर दुरुस्ती','before':before,'after':after})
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
        # V2 stores the signed adjustment, not a second rate chart.
        if row.bakshis_rate_adjustment is not None:
            rate += dec(row.bakshis_rate_adjustment)
            if rate < 0:
                raise RateChartError('Bonus rule is incompatible with the milk rate')
            amount = cash(rate * dec(row.quantity))
        elif row.bakshis_mode not in (None, 'NONE'):
            raise RateChartError('Legacy bonus valuation requires individual review before chart replacement')
        previous = Decimal(str(row.calculated_amount if row.calculated_amount is not None else row.amount or 0))
        if amount != previous:
            ledger.post(row.customer_id, 'milk_correction', amount-previous,
                        'Milk term rate revised', f'milk-rate-{chart.id}-row-{row.id}', row.collection_date)
            if row.bakshis_rate_adjustment is not None:
                note=V3Notification(dairy_id=dairy_id,farmer_id=row.customer_id,kind='MILK_RATE_CORRECTED',
                    title='दूध दर दुरुस्ती',message='सुधारित: '+farmer_milk_message(db,dairy_id,row.customer_id,row.collection_date,row.session,row.milk_type,row.quantity,row.fat,row.snf,rate,amount,row.bakshis_withheld,row.bakshis_rate))
                db.add(note);db.flush();db.add(V3OutboxEvent(dairy_id=dairy_id,notification_id=note.id,event_type=note.kind))
        row.rate_chart_id, row.rate_per_litre, row.calculated_amount, row.amount = chart.id, rate, amount, amount
    try:
        standard, _ = service.calculate(chart, Decimal('1'), Decimal('3.5'), Decimal('8.5'))
    except RateChartError:
        standard = None
    # A rate-change message must match the farmer's actual applicable rate,
    # just like the daily collection message. Read rules in a single batch.
    policy=dairy_rule(db,dairy_id,day) if kind=='cow' else None
    rules={}
    if policy:
        for rule in db.query(FarmerBakshisRule).filter(FarmerBakshisRule.dairy_id==dairy_id,
                FarmerBakshisRule.effective_from<=day).order_by(FarmerBakshisRule.effective_from).all():
            rules[rule.farmer_id]=rule
    notices=[]
    for (fid,) in db.query(Customer.id).filter_by(dairy_id=dairy_id,active=True).all():
        detail='FAT 3.5 / SNF 8.5: दरपत्रकात उपलब्ध नाही.'
        if standard is not None:
            proxy=SimpleNamespace(dairy_id=dairy_id,farmer_id=fid,collection_date=day,milk_type=kind)
            applicable,total,meta=quote(db,proxy,standard,Decimal('1'),rules=(policy,rules.get(fid)))
            shown=farmer_milk_line(dict(litres='1',rate=applicable,amount=total,**meta))
            detail=f'FAT 3.5 / SNF 8.5: ₹{dec(shown["rate"]):.2f}/लि.'
        message=f'{day.strftime("%d/%m/%Y")} नवीन {"गाय" if kind=="cow" else "म्हैस"} दूध दर. {detail}'
        notices.append(V3Notification(dairy_id=dairy_id,farmer_id=fid,kind='RATE_CHANGED',
                        title='दूध दर बदलला',message=message))
    db.add_all(notices)
    db.flush()
    db.add_all([V3OutboxEvent(dairy_id=dairy_id, notification_id=n.id, event_type='RATE_CHANGED') for n in notices])
    return chart
