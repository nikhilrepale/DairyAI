"""Dairy-scoped daily operational totals, not a second billing ledger."""
from datetime import date
from sqlalchemy import and_, func, or_, cast, String
from ..models import (Advance, BillingPeriod, CustomerBill, MilkDispatch, FeedProduct, FeedSale,
                      FeedSaleItem, ScanRow,
                      ScanBatch, V3MilkCollection, V3MilkValuation)
from .settlements import ZERO, dec, cash


def milk_days(db, dairy_id: int, start: date, end: date):
    """The same purchase/dispatch source for home and business reports, batched by range."""
    from collections import defaultdict
    days = defaultdict(lambda: dict(incoming_litres=ZERO, incoming_amount=ZERO, pending_prices=0,
        outgoing_litres=ZERO, outgoing_amount=ZERO, dispatch_count=0, lines=[]))
    legacy = (db.query(ScanRow.id, ScanRow.collection_date, ScanRow.customer_id, ScanRow.session,
                       ScanRow.milk_type, ScanRow.quantity, ScanRow.calculated_amount)
              .join(ScanBatch, and_(ScanBatch.id == ScanRow.batch_id, ScanBatch.dairy_id == dairy_id))
              .filter(ScanRow.dairy_id == dairy_id, ScanRow.approved.is_(True),
                      ScanBatch.kind.in_(['milk', 'MILK_REGISTER']),
                      ScanRow.collection_date.between(start,end), ScanRow.customer_id.isnot(None)).all())
    def key(day, fid, shift, kind):
        return day, fid, str(shift or '').strip().lower(), str(kind or '').strip().lower()
    existing = {key(day,fid,shift,kind) for _,day,fid,shift,kind,_,_ in legacy}
    ambiguous = {(day,fid) for _,day,fid,shift,kind,_,_ in legacy if not shift or not kind}
    def add(day, fid, rid, qty, amount):
        item = days[day]
        item['incoming_litres'] += dec(qty)
        if amount is None:
            item['pending_prices'] += 1
        else:
            item['incoming_amount'] += dec(amount)
            item['lines'].append((fid, dict(date=day.isoformat(), scan_row_id=rid,
                                            litres=dec(qty), amount=dec(amount))))
    for rid,day,fid,_,_,qty,amount in legacy:
        add(day,fid,rid,qty,amount)
    rows = (db.query(V3MilkCollection.id,V3MilkCollection.collection_date,V3MilkCollection.farmer_id,
                     V3MilkCollection.shift,V3MilkCollection.milk_type,V3MilkCollection.quantity_litres,
                     V3MilkCollection.state,V3MilkValuation.amount)
            .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                             V3MilkValuation.dairy_id == dairy_id))
            .filter(V3MilkCollection.dairy_id == dairy_id,
                    V3MilkCollection.collection_date.between(start,end),
                    V3MilkCollection.state.in_(['RECEIVED', 'PRICED'])).all())
    for rid,day,fid,shift,kind,qty,state,amount in rows:
        if (day,fid) in ambiguous or key(day,fid,shift,kind) in existing:
            continue
        add(day,fid,rid,qty,amount if state=='PRICED' else None)
    for day, litres, amount, count in db.query(MilkDispatch.dispatch_date,
            func.sum(MilkDispatch.litres),func.sum(MilkDispatch.amount),func.count(MilkDispatch.id)).filter(
            MilkDispatch.dairy_id==dairy_id,MilkDispatch.voided_at.is_(None),
            MilkDispatch.dispatch_date.between(start,end)).group_by(MilkDispatch.dispatch_date):
        days[day].update(outgoing_litres=dec(litres),outgoing_amount=cash(amount),dispatch_count=count)
    return days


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
            'milk_margin': None if pending else str(cash(dec(outgoing_amount) - incoming_amount)),
            'advance_outstanding': str(cash(outstanding)), 'month_billed_interest': str(cash(interest)),
            'feed_sales_amount': str(cash(feed_amount)),
            'feed_sales_quantities': [{'unit': unit, 'quantity': str(dec(qty))}
                                     for unit, qty in feed_quantities],
            'low_stock_count': low_stock, 'pending_review_count': pending_review}
