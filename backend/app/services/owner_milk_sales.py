"""Dairy-scoped daily operational totals, not a second billing ledger."""
from datetime import date
from sqlalchemy import and_, func, or_
from ..models import (Advance, BillingPeriod, CustomerBill, MilkDispatch, FeedProduct, FeedSale,
                      FeedSaleItem, ScanRow,
                      ScanBatch, V3MilkCollection, V3MilkValuation)
from .settlements import ZERO, dec, cash


def daily_owner_summary(db, dairy_id: int, day: date) -> dict:
    # Include physical arrivals still waiting for quality testing. Only show
    # monetary value already calculated; never invent a rate for pending milk.
    legacy = (db.query(ScanRow.customer_id, ScanRow.session, ScanRow.milk_type,
                       ScanRow.quantity, ScanRow.calculated_amount)
              .join(ScanBatch, and_(ScanBatch.id == ScanRow.batch_id,
                                    ScanBatch.dairy_id == dairy_id))
              .filter(ScanRow.dairy_id == dairy_id, ScanRow.approved.is_(True),
                      ScanBatch.kind.in_(['milk', 'MILK_REGISTER']),
                      ScanRow.collection_date == day, ScanRow.customer_id.isnot(None)).all())
    def key(fid, shift, kind):
        return fid, str(shift or '').strip().lower(), str(kind or '').strip().lower()
    existing = {key(fid, shift, kind) for fid, shift, kind, _, _ in legacy}
    ambiguous = {fid for fid, shift, kind, _, _ in legacy if not shift or not kind}
    incoming_litres = sum((dec(qty) for _, _, _, qty, _ in legacy), ZERO)
    incoming_amount = sum((dec(amount) for _, _, _, _, amount in legacy), ZERO)
    pending = sum(1 for _, _, _, _, amount in legacy if amount is None)
    rows = (db.query(V3MilkCollection, V3MilkValuation.amount)
            .outerjoin(V3MilkValuation, and_(V3MilkValuation.collection_id == V3MilkCollection.id,
                                             V3MilkValuation.dairy_id == dairy_id))
            .filter(V3MilkCollection.dairy_id == dairy_id,
                    V3MilkCollection.collection_date == day,
                    V3MilkCollection.state.in_(['RECEIVED', 'PRICED'])).all())
    for collection, amount in rows:
        if collection.farmer_id in ambiguous or key(collection.farmer_id, collection.shift,
                                                       collection.milk_type) in existing:
            continue
        incoming_litres += dec(collection.quantity_litres)
        if collection.state == 'PRICED' and amount is not None:
            incoming_amount += dec(amount)
        else:
            pending += 1
    outgoing_litres, outgoing_amount = db.query(
        func.sum(MilkDispatch.litres), func.sum(MilkDispatch.amount)
    ).filter_by(dairy_id=dairy_id, dispatch_date=day, voided_at=None).one()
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
        and_(c.state == 'PRICED', c.delivery_state.in_(['READY', 'CHECK'])))).scalar()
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
