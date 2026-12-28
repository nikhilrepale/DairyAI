"""Dairy-scoped daily operational totals, not a second billing ledger."""
from datetime import date
from sqlalchemy import and_, func, or_, cast, String
from ..models import (Advance, BillingPeriod, CustomerBill, MilkDispatch, FeedProduct, FeedSale,
                      FeedSaleItem, ScanRow,
                      ScanBatch, V3MilkCollection, V3MilkValuation, V3MilkQualityTest)
from .settlements import ZERO, dec, cash


def milk_days(db, dairy_id: int, start: date, end: date, *, operational=False):
    """Approved milk only; a day is complete when both sides of every shift are reviewed.

    Historical dispatches marked LEGACY remain visible without pretending that
    an owner clicked approval. New entries never enter these totals until approved.
    """
    from collections import defaultdict
    def blank():
        return dict(incoming_litres=ZERO, incoming_amount=ZERO, pending_prices=0,
            pending_purchase=0, pending_sales=0, outgoing_litres=ZERO, outgoing_amount=ZERO,
            dispatch_count=0, purchase_count=0, lines=[], purchase_shifts=set(), sale_shifts=set(),
            shifts=defaultdict(lambda: dict(incoming_litres=ZERO, outgoing_litres=ZERO, incoming_amount=ZERO, outgoing_amount=ZERO, missing=0, purchases=0, sales=0,
                **{f'{side}_{metric}_{part}':ZERO for side in ('incoming','outgoing') for metric in ('fat','snf') for part in ('litres','sum')})),
            incoming_fat_sum=ZERO, incoming_snf_sum=ZERO, incoming_fat_litres=ZERO, incoming_snf_litres=ZERO,
            outgoing_fat_sum=ZERO, outgoing_snf_sum=ZERO, outgoing_fat_litres=ZERO, outgoing_snf_litres=ZERO)
    days = defaultdict(blank)

    def key(day, fid, shift, kind):
        return day, fid, str(shift or '').strip().lower(), str(kind or '').strip().lower()

    def quality(item, side, qty, fat, snf):
        for metric, reading in (('fat',fat),('snf',snf)):
            if reading is not None and dec(reading)>0:
                item[f'{side}_{metric}_sum'] += qty * dec(reading)
                item[f'{side}_{metric}_litres'] += qty

    def add(day, fid, rid, shift, qty, amount, fat, snf, kind, mode, premium, held):
        item = days[day]
        qty = dec(qty)
        if amount is None:
            item['pending_prices'] += 1
            if not operational:
                item['pending_purchase'] += 1
                return
            item['incoming_litres'] += qty
            quality(item,'incoming',qty,fat,snf)
            bucket = item['shifts'][shift]
            quality(bucket,'incoming',qty,fat,snf)
            bucket['incoming_litres'] += qty
            bucket['missing'] += 1
            bucket['purchases'] += 1
            return
        if operational:
            bucket = item['shifts'][shift]
            quality(bucket,'incoming',qty,fat,snf)
            bucket['incoming_litres'] += qty
            bucket['incoming_amount'] += dec(amount)
            bucket['purchases'] += 1
        item['incoming_litres'] += qty
        item['incoming_amount'] += dec(amount)
        item['purchase_count'] += 1
        item['purchase_shifts'].add(shift)
        quality(item,'incoming',qty,fat,snf)
        item['lines'].append((fid, dict(date=day.isoformat(), scan_row_id=rid,
                                      litres=qty, amount=dec(amount), milk_type=kind,
                                      immediate_bakshis=cash(qty*dec(premium)) if mode=='IMMEDIATE' else ZERO,
                                      deferred_bakshis=cash(held))))

    legacy = (db.query(ScanRow.id, ScanRow.collection_date, ScanRow.customer_id, ScanRow.session,
                       ScanRow.milk_type, ScanRow.quantity, ScanRow.calculated_amount, ScanRow.fat,
                       ScanRow.snf, ScanRow.bakshis_mode, ScanRow.bakshis_rate, ScanRow.bakshis_withheld, ScanRow.approved)
              .join(ScanBatch, and_(ScanBatch.id == ScanRow.batch_id, ScanBatch.dairy_id == dairy_id))
              .filter(ScanRow.dairy_id == dairy_id, ScanRow.approval_status!='deleted',
                      ScanBatch.kind.in_(['milk', 'MILK_REGISTER']),
                      ScanRow.collection_date.between(start,end)).all())
    existing = {key(day,fid,shift,kind) for _,day,fid,shift,kind,*tail in legacy if tail[-1] and fid is not None}
    ambiguous = {(day,fid) for _,day,fid,shift,kind,*tail in legacy if tail[-1] and fid is not None and (not shift or not kind)}
    for rid,day,fid,shift,kind,qty,amount,fat,snf,mode,premium,held,approved in legacy:
        if not approved or fid is None:
            days[day]['pending_purchase'] += 1
            continue
        add(day,fid,rid,shift,qty,amount,fat,snf,kind,mode,premium,held)
    rows = (db.query(V3MilkCollection, V3MilkValuation, V3MilkQualityTest)
            .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                             V3MilkValuation.dairy_id == dairy_id))
            .outerjoin(V3MilkQualityTest, and_(V3MilkQualityTest.collection_id == V3MilkCollection.id,
                                               V3MilkQualityTest.dairy_id == dairy_id))
            .filter(V3MilkCollection.dairy_id == dairy_id,
                    V3MilkCollection.collection_date.between(start,end),
                    V3MilkCollection.state.in_(['RECEIVED', 'PRICED'])).all())
    if operational:
        from .rate_charts import RateChartService, RateChartError
        from .bakshis import quote
        rates = RateChartService(db, dairy_id, 0)
        charts = {}
    for row,valuation,test in rows:
        day,fid,shift,kind=row.collection_date,row.farmer_id,row.shift,row.milk_type
        item=days[day]
        if (day,fid) in ambiguous or key(day,fid,shift,kind) in existing:
            # Do not count a duplicate twice or publish a margin while ambiguous.
            item['pending_purchase'] += 1
            continue
        awaiting = row.state!='PRICED' or row.delivery_state!='SENT' or row.pending_review or valuation is None or test is None
        if awaiting:
            item['pending_purchase'] += 1
            if not operational:
                if row.state!='PRICED' or valuation is None or test is None:
                    item['pending_prices'] += 1
                continue
        if not operational or (valuation is not None and test is not None and not row.pending_review):
            add(day,fid,row.id,shift,row.quantity_litres,valuation.amount,test.fat,test.snf,kind,valuation.bakshis_mode,valuation.bakshis_rate,valuation.bakshis_withheld)
        else:
            # Read-only preview of saved entries. Never create a valuation, send a
            # message, or change the frozen billing ledger. Pending cancellations
            # keep their posted value until confirmed.
            proposal = row.pending_review or {}
            deleting = proposal.get('action') == 'DELETE'
            qty = dec(proposal.get('litres', row.quantity_litres)) if not deleting else row.quantity_litres
            fat = proposal.get('fat', test.fat if test else row.collector_fat) if not deleting else (test.fat if test else row.collector_fat)
            snf = proposal.get('snf', test.snf if test else row.collector_snf) if not deleting else (test.snf if test else row.collector_snf)
            amount = valuation.amount if deleting and valuation else proposal.get('amount') if proposal and not deleting else None
            if amount is None and fat is not None and snf is not None:
                try:
                    key2 = (kind, day)
                    if key2 not in charts:
                        try: charts[key2] = rates.get_active_chart(kind, day)
                        except RateChartError as exc: charts[key2] = exc
                    if isinstance(charts[key2], RateChartError): raise charts[key2]
                    rate, _ = rates.calculate(charts[key2], qty, dec(fat), dec(snf))
                    _, amount, _ = quote(db,row,rate,qty)
                except RateChartError:
                    pass
            add(day,fid,row.id,shift,qty,amount,fat,snf,kind,None,ZERO,ZERO)
    sales = db.query(MilkDispatch).filter(
        MilkDispatch.dairy_id==dairy_id, MilkDispatch.voided_at.is_(None),
        MilkDispatch.dispatch_date.between(start,end)).all()
    for sale in sales:
        item=days[sale.dispatch_date]
        if sale.approval_status not in ('APPROVED','LEGACY'):
            item['pending_sales']+=1
            if not operational:
                continue
        qty=dec(sale.litres)
        if operational:
            bucket = item['shifts'][sale.shift]
            quality(bucket,'outgoing',qty,sale.fat,sale.snf)
            bucket['outgoing_litres'] += qty
            bucket['outgoing_amount'] += dec(sale.amount)
            bucket['sales'] += 1
        item['outgoing_litres']+=qty
        item['outgoing_amount']+=dec(sale.amount)
        item['dispatch_count']+=1
        item['sale_shifts'].add(sale.shift)
        quality(item,'outgoing',qty,sale.fat,sale.snf)
    return days


def margin_ready(item):
    """No provisional amount and no unmatched known shift may create a margin."""
    if item['pending_purchase'] or item['pending_sales'] or item['pending_prices']:
        return False
    if not item['purchase_count'] or not item['dispatch_count']:
        return False
    purchase, sale = item['purchase_shifts'], item['sale_shifts']
    # Unshifted legacy dispatches can only be compared at day granularity.
    return None in purchase or None in sale or purchase == sale


def average_quality(item, side, metric):
    litres=item[f'{side}_{metric}_litres']
    # Do not invent measurements for legacy rows with missing readings.
    if not litres or litres!=item[f'{side}_litres']:
        return None
    return str(cash(item[f'{side}_{metric}_sum']/litres))


def live_milk_summary(db, dairy_id, day):
    """Operational preview; confirmed totals remain authoritative for billing."""
    item = milk_days(db, dairy_id, day, day, operational=True)[day]
    shifts = {}
    for name in ('morning', 'evening'):
        x = item['shifts'][name]
        shifts[name] = {
            'incoming_litres': str(x['incoming_litres']), 'outgoing_litres': str(x['outgoing_litres']),
            'incoming_amount': None if x['missing'] else str(cash(x['incoming_amount'])),
            'outgoing_amount': str(cash(x['outgoing_amount'])),
            **{f'{side}_{metric}': average_quality(x,side,metric)
               for side in ('incoming','outgoing') for metric in ('fat','snf')},
            'margin': str(cash(x['outgoing_amount'] - x['incoming_amount']))
                if x['purchases'] and x['sales'] and not x['missing'] else None,
        }
    return {
        'incoming_litres': str(item['incoming_litres']), 'outgoing_litres': str(item['outgoing_litres']),
        'incoming_amount': None if item['pending_prices'] else str(cash(item['incoming_amount'])),
        'outgoing_amount': str(cash(item['outgoing_amount'])),
        'milk_margin': str(cash(item['outgoing_amount'] - item['incoming_amount']))
            if item['purchase_count'] and item['dispatch_count'] and not item['pending_prices'] else None,
        'incoming_fat': average_quality(item,'incoming','fat'), 'incoming_snf': average_quality(item,'incoming','snf'),
        'outgoing_fat': average_quality(item,'outgoing','fat'), 'outgoing_snf': average_quality(item,'outgoing','snf'),
        'pending_prices': item['pending_prices'], 'shifts': shifts,
    }


def daily_owner_summary(db, dairy_id: int, day: date) -> dict:
    item = milk_days(db,dairy_id,day,day)[day]
    incoming_litres, incoming_amount, pending = item['incoming_litres'],item['incoming_amount'],item['pending_prices']
    outgoing_litres,outgoing_amount=item['outgoing_litres'],item['outgoing_amount']
    outstanding = db.query(func.sum(Advance.outstanding)).filter_by(dairy_id=dairy_id).scalar()
    # Incurred = interest posted in finalized bills whose term ends in this
    # month. Draft estimates and actual cash collection are not conflated.
    interest = (db.query(func.sum(CustomerBill.advance_interest))
                .join(BillingPeriod, and_(BillingPeriod.id == CustomerBill.period_id,
                                          BillingPeriod.dairy_id == dairy_id))
                .filter(CustomerBill.dairy_id == dairy_id, CustomerBill.status == 'FINALIZED',
                        BillingPeriod.status == 'FINALIZED',
                        BillingPeriod.end_date.between(day.replace(day=1), day)).scalar())
    # Sum each receipt once; quantities are grouped by their actual units.
    # Cancelled receipts must contribute neither amount nor physical quantity.
    live_sales = (FeedSale.dairy_id == dairy_id, FeedSale.sale_date == day,
                  FeedSale.voided_at.is_(None))
    feed_amount = db.query(func.sum(FeedSale.total_amount)).filter(*live_sales).scalar()
    feed_quantities = (db.query(FeedProduct.unit, func.sum(FeedSaleItem.quantity))
                       .select_from(FeedSale)
                       .join(FeedSaleItem, and_(FeedSaleItem.sale_id == FeedSale.id,
                                               FeedSaleItem.dairy_id == dairy_id))
                       .join(FeedProduct, and_(FeedProduct.id == FeedSaleItem.product_id,
                                              FeedProduct.dairy_id == dairy_id))
                       .filter(*live_sales)
                       .group_by(FeedProduct.unit).order_by(FeedProduct.unit).all())
    low_stock = db.query(func.count(FeedProduct.id)).filter(
        FeedProduct.dairy_id == dairy_id, FeedProduct.active.is_(True),
        FeedProduct.stock_quantity <= FeedProduct.low_stock_threshold).scalar()
    # Mirrors the unfiltered checking register, including older unsent entries.
    c = V3MilkCollection
    pending_review = db.query(func.count(c.id)).filter(
        c.dairy_id == dairy_id, or_(c.state == 'RECEIVED',
        and_(c.state == 'PRICED', c.delivery_state.in_(['READY', 'CHECK'])), and_(c.pending_review.isnot(None),cast(c.pending_review,String)!='null'))).scalar()
    return {'date': day.isoformat(), 'incoming_litres': str(incoming_litres),
            'incoming_amount': str(cash(incoming_amount)), 'pending_prices': pending,
            'outgoing_litres': str(dec(outgoing_litres)), 'outgoing_amount': str(cash(outgoing_amount)),
            # Operational spread only, not inventory-adjusted profit. Pending
            # purchase prices must not inflate today's margin.
            'milk_margin': str(cash(dec(outgoing_amount) - incoming_amount)) if margin_ready(item) else None,
            'milk_approval_complete': margin_ready(item),
            'pending_purchase_count': item['pending_purchase'],
            'pending_sales_count': item['pending_sales'],
            'incoming_fat': average_quality(item,'incoming','fat'),
            'incoming_snf': average_quality(item,'incoming','snf'),
            'outgoing_fat': average_quality(item,'outgoing','fat'),
            'outgoing_snf': average_quality(item,'outgoing','snf'),
            'advance_outstanding': str(cash(outstanding)), 'month_billed_interest': str(cash(interest)),
            'feed_sales_amount': str(cash(feed_amount)),
            'feed_sales_quantities': [{'unit': unit, 'quantity': str(dec(qty))}
                                     for unit, qty in feed_quantities],
            'low_stock_count': low_stock, 'pending_review_count': pending_review,
            'pending_feed_count': db.query(func.count(FeedSale.id)).filter(
                FeedSale.dairy_id==dairy_id, FeedSale.voided_at.is_(None),
                FeedSale.notice_state=='PENDING').scalar(),
            'operational': live_milk_summary(db,dairy_id,day),
            'pending_sales_global_count': db.query(func.count(MilkDispatch.id)).filter(
                MilkDispatch.dairy_id==dairy_id, MilkDispatch.voided_at.is_(None),
                MilkDispatch.approval_status.in_(['PENDING','RETURNED'])).scalar()}


def term_milk_margin(db, dairy_id: int, start: date, end: date) -> dict:
    """Only the approved direct milk margin; never receipts minus farmer payouts."""
    days = milk_days(db, dairy_id, start, end)
    active = [day for day, item in days.items() if any(item[k] for k in
              ('purchase_count', 'dispatch_count', 'pending_purchase', 'pending_sales', 'pending_prices'))]
    pending_purchase = sum(item['pending_purchase'] for item in days.values())
    pending_sales = sum(item['pending_sales'] for item in days.values())
    ready = bool(active) and all(margin_ready(days[day]) for day in active)
    return {
        'margin': str(cash(sum((days[day]['outgoing_amount'] - days[day]['incoming_amount']
                                for day in active), ZERO))) if ready else None,
        'pending_purchase': pending_purchase, 'pending_sales': pending_sales,
        'first_sale_review_day': min((day.isoformat() for day in active if days[day]['pending_sales']), default=None),
        'complete': ready,
    }
