"""Dealer payables independent of farmer milk billing. Actual money is immutable."""
from datetime import date, datetime, timezone
from decimal import Decimal
from hashlib import sha256
from unicodedata import normalize

from sqlalchemy import func
from ..models import AuditLog, FeedDealer, FeedDealerPayment, FeedSale, StockPurchase, StockMovement, FeedProduct
from .feed_inventory import FeedInventoryError, FeedInventoryService, _money, _quantity, payload_fingerprint
from .platform_remittance import india_today


def valid_day(day):
    if day > india_today():
        raise FeedInventoryError("Future transaction date", 422)


def dealer(db, did, dealer_id, lock=False):
    q = db.query(FeedDealer).filter_by(dairy_id=did, id=dealer_id)
    found = (q.with_for_update() if lock else q).first()
    if found is None:
        raise FeedInventoryError("Dealer not found", 404)
    return found


def create_dealer(db, did, name, opening_balance=Decimal("0"), opening_date=None):
    name = ' '.join(normalize('NFC', name).split())
    if not name or len(name) > 160:
        raise FeedInventoryError("Enter dealer name", 422)
    opening_balance = _money(opening_balance)
    if opening_balance and not opening_date:
        raise FeedInventoryError("Opening balance needs an effective date", 422)
    if opening_date:
        valid_day(opening_date)
    key = name.casefold()
    old = db.query(FeedDealer).filter_by(dairy_id=did, name_key=key).first()
    if old:
        if opening_balance and (old.opening_balance != opening_balance or old.opening_date != opening_date):
            raise FeedInventoryError("Dealer already exists; opening balance cannot be overwritten", 409)
        return old
    row = FeedDealer(dairy_id=did, name=name, name_key=key, opening_balance=opening_balance, opening_date=opening_date)
    db.add(row)
    db.flush()
    return row


def payment(db, did, uid, dealer_id, paid_on, amount, method, key, purchase_id=None):
    dealer(db, did, dealer_id, lock=True)
    valid_day(paid_on)
    amount = _money(amount)
    if amount <= 0 or method not in ('CASH', 'UPI', 'BANK', 'UNKNOWN'):
        raise FeedInventoryError("Check payment amount and method", 422)
    old = db.query(FeedDealerPayment).filter_by(dairy_id=did, request_key=key).first()
    if old:
        if (old.dealer_id, old.paid_on, old.amount, old.method, old.purchase_id) != (dealer_id, paid_on, amount, method, purchase_id):
            raise FeedInventoryError("Payment request was already used", 409)
        return old
    if db.query(AuditLog.id).filter_by(dairy_id=did, action="feed_dealer_payment_removed", entity_id=sha256(key.encode()).hexdigest()).first():
        raise FeedInventoryError("Payment was already removed; reload the ledger", 409)
    row = FeedDealerPayment(dairy_id=did, dealer_id=dealer_id, purchase_id=purchase_id,
                           paid_on=paid_on, amount=amount, method=method, request_key=key, created_by=uid)
    db.add(row)
    db.flush()
    FeedInventoryService(db, did, uid)._audit('feed_dealer_payment', 'feed_dealer_payment', row.id,
        {'dealer_id': dealer_id, 'purchase_id': purchase_id, 'amount': str(amount), 'method': method, 'paid_on': str(paid_on)})
    return row


def purchase(db, did, uid, values):
    valid_day(values['purchase_date'])
    d = dealer(db, did, values['dealer_id'], lock=True)
    paid = values.get('paid_amount', Decimal('0'))
    expected = _money(values['quantity'] * values['purchase_rate'])
    if paid > expected:
        raise FeedInventoryError("Payment exceeds this purchase; record dealer advances separately", 422)
    if paid and not values.get('payment_method'):
        raise FeedInventoryError("Select payment method", 422)
    service = FeedInventoryService(db, did, uid)
    # Hash includes the complete request including sale rate and payment details.
    # Retrying cannot change a prior receipt or post the dealer payment twice.
    row, created = service.purchase({**values, 'supplier': d.name}, payload_fingerprint(values))
    if created:
        product = service._product(row.product_id, lock=True)
        if values.get('selling_price') is not None:
            product.selling_price = values['selling_price']
        if paid:
            payment(db, did, uid, d.id, values['purchase_date'], paid, values['payment_method'],
                    'purchase-' + str(row.id), row.id)
    return row, created


def purchase_receipt(db, did, uid, values):
    """One dealer receipt, multiple stock lines, one actual payment; atomic retry."""
    from hashlib import sha256
    valid_day(values['purchase_date'])
    from .feed_inventory import lock_feed_writes
    lock_feed_writes(db, did)
    dealer(db, did, values['dealer_id'], lock=True)
    lines = values['lines']
    paid = values['paid_amount']
    total = sum((_money(x['quantity'] * x['purchase_rate']) for x in lines), Decimal('0'))
    if paid > total or (paid and not values.get('payment_method')):
        raise FeedInventoryError("Check receipt payment and total", 422)
    if len({line['product_id'] for line in lines}) != len(lines):
        raise FeedInventoryError("Combine repeated products on the same receipt", 422)
    key = 'v514receipt-' + sha256(values['idempotency_key'].encode()).hexdigest()[:40]
    fingerprint = payload_fingerprint(values)
    if db.query(StockPurchase.id).filter_by(
            dairy_id=did, dealer_id=values['dealer_id'], purchase_date=values['purchase_date'],
            voided_at=None).filter(StockPurchase.invoice_reference != key).first():
        raise FeedInventoryError("या व्यापाऱ्याची खरेदी या दिवशी आधीच नोंदली आहे", 409)
    # Force an outer write transaction before nested stock savepoints (SQLite
    # otherwise can release a first savepoint as an independent transaction).
    # On PostgreSQL dealer locking serialises all receipt retries.
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    rows = []
    for index, line in enumerate(lines):
        row, _ = purchase(db,did,uid,{**line,'dealer_id':values['dealer_id'],
            'purchase_date':values['purchase_date'],'paid_amount':Decimal('0'),
            'payment_method':None,'idempotency_key':key+'-'+str(index),
            'invoice_reference':key,'receipt_fingerprint':fingerprint})
        rows.append(row)
    if paid:
        payment(db,did,uid,values['dealer_id'],values['purchase_date'],paid,
                values['payment_method'],key+'-payment',rows[0].id)
    return {'receipt':key,'ids':[r.id for r in rows],'total':str(total),'paid':str(paid)}


def cancel_purchase(db, did, uid, purchase_id, reason):
    row = db.query(StockPurchase).filter_by(id=purchase_id, dairy_id=did).with_for_update().first()
    if not row:
        raise FeedInventoryError("Purchase not found", 404)
    if row.voided_at:
        return row
    if (row.invoice_reference or "").startswith("v516batch-"):
        from .feed_purchase_register import reverse_purchase
        return reverse_purchase(db, did, uid, row, reason)
    service = FeedInventoryService(db, did, uid)
    if row.dealer_id:
        dealer(db, did, row.dealer_id, lock=True)
    product = service._product(row.product_id, lock=True, active=False)
    left = _quantity(product.stock_quantity - row.quantity)
    if left < 0:
        raise FeedInventoryError("Stock has already been used; reconcile inventory first", 409)
    # Only undo purchases whose stock is still present. Never recalculate costs
    # of sold items, or pretend that an actual dealer payment was returned.
    remainder_value = product.stock_quantity * product.average_cost - row.quantity * row.purchase_rate
    if left and remainder_value < 0:
        raise FeedInventoryError("Stock cost cannot be safely reversed; reconcile inventory first", 409)
    product.stock_quantity = left
    product.average_cost = _money(remainder_value / left) if left else Decimal('0')
    row.voided_at = datetime.now(timezone.utc)
    row.voided_by = uid
    row.void_reason = reason
    db.add(StockMovement(dairy_id=did, product_id=row.product_id, movement_type='adjustment',
        quantity_delta=-row.quantity, unit_cost=row.purchase_rate, reference_type='stock_purchase',
        reference_id=row.id, reason='purchase_void', created_by=uid))
    service._audit('feed_purchase_voided', 'stock_purchase', row.id,
        {'reason': reason, 'dealer_id': row.dealer_id, 'payment_preserved': True})
    db.flush()
    return row


def accounts(db, did, start, end):
    if start > end:
        raise FeedInventoryError("Invalid date range", 422)
    sales_total, deduction_total = db.query(
        func.coalesce(func.sum(FeedSale.total_amount), 0),
        func.coalesce(func.sum(FeedSale.bill_amount), 0)).filter(
        FeedSale.dairy_id == did, FeedSale.sale_date.between(start, end), FeedSale.voided_at.is_(None)
    ).one()
    receipts = dict(db.query(FeedSale.payment_mode, func.coalesce(func.sum(FeedSale.paid_amount), 0)).filter(
        FeedSale.dairy_id == did, FeedSale.sale_date.between(start,end), FeedSale.payment_mode != 'BILL'
    ).group_by(FeedSale.payment_mode).all())
    refunds = dict(db.query(FeedSale.refund_method, func.coalesce(func.sum(FeedSale.paid_amount), 0)).filter(
        FeedSale.dairy_id == did, FeedSale.refunded_on.between(start,end)
    ).group_by(FeedSale.refund_method).all())
    purchase_q = db.query(StockPurchase).filter_by(dairy_id=did, voided_at=None)
    # Round each line separately, matching the journal amount.
    purchases = purchase_q.filter(StockPurchase.purchase_date.between(start,end)).all()
    due_rows = purchase_q.filter(StockPurchase.purchase_date <= end, StockPurchase.dealer_id.is_not(None)).all()
    paid_rows = db.query(FeedDealerPayment).filter(FeedDealerPayment.dairy_id==did, FeedDealerPayment.paid_on<=end).all()
    dues, paid = {}, {}
    for r in due_rows:
        dues[r.dealer_id] = dues.get(r.dealer_id, Decimal('0')) + _money(r.quantity*r.purchase_rate)
    for r in paid_rows:
        paid[r.dealer_id] = paid.get(r.dealer_id, Decimal('0')) + r.amount
    dealers = []
    for d in db.query(FeedDealer).filter_by(dairy_id=did).order_by(FeedDealer.name).all():
        opening = d.opening_balance if d.opening_date and d.opening_date <= end else Decimal('0')
        dealers.append({'id':d.id, 'name':d.name, 'opening_balance':str(opening),
            'opening_date':str(d.opening_date) if d.opening_date else None,
            'purchases':str(dues.get(d.id,0)), 'paid':str(paid.get(d.id,0)),
            'balance':str(opening+dues.get(d.id,0)-paid.get(d.id,0))})
    return {'sales_total':str(sales_total), 'bill_deduction_sales':str(deduction_total),
            'cash_received':str(receipts.get('CASH',0)), 'upi_received':str(receipts.get('UPI',0)), 'unclassified_received':str(receipts.get('RECEIVED',0)),
            'cash_refunded':str(refunds.get('CASH',0)), 'upi_refunded':str(refunds.get('UPI',0)),
            'purchase_total':str(sum((_money(r.quantity*r.purchase_rate) for r in purchases), Decimal('0'))),
            'unassigned_purchases':str(sum((_money(r.quantity*r.purchase_rate) for r in purchases if not r.dealer_id), Decimal('0'))),
            'dealer_paid':str(sum((r.amount for r in paid_rows if r.paid_on>=start), Decimal('0'))),
            'dealer_due':str(sum(max(Decimal('0'),Decimal(d['balance'])) for d in dealers)),
            'dealer_credit':str(sum(max(Decimal('0'),-Decimal(d['balance'])) for d in dealers)),
            'dealers':dealers}
