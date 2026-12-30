"""v516 purchase register: atomic batches, auditable corrections and linked payments.

No schema changes. StockPurchase/StockMovement/FeedDealerPayment remain the
authoritative journals. Audit metadata retains the original entered sale rate
and inventory snapshot for a safe, exact reversal of an untouched arrival.
"""
from collections import OrderedDict
from datetime import datetime, timezone
from decimal import Decimal
from hashlib import sha256
import re

from ..models import AuditLog, Dairy, FeedDealerPayment, FeedProduct, StockMovement, StockPurchase
from .audit import record_audit
from .feed_inventory import FeedInventoryError, FeedInventoryService, _money, _quantity, payload_fingerprint
from .feed_accounts import dealer, payment, purchase, valid_day

ZERO = Decimal("0")
RECEIPT_RE = re.compile(r"(?:v514receipt-[0-9a-f]{40}|v516batch-[0-9a-f]{40}-[0-9]+)\Z")


def _write_lock(db, did):
    # SQLite must start a real outer transaction before purchase() savepoints.
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    db.query(Dairy.id).filter_by(id=did).with_for_update().one()


def _token(key):
    return sha256(key.encode()).hexdigest()[:40]


def _journal(db, did, action, key):
    return db.query(AuditLog).filter_by(dairy_id=did, action=action, entity_id=str(key)).order_by(AuditLog.id.desc()).first()


def _same_request(existing, fingerprint):
    if existing.details.get("fingerprint") != fingerprint:
        raise FeedInventoryError("This request was already used with different entries", 409)


def _rows(db, did, receipt, lock=False):
    if not RECEIPT_RE.fullmatch(receipt):
        raise FeedInventoryError("Receipt not found", 404)
    q = db.query(StockPurchase).filter_by(dairy_id=did, invoice_reference=receipt).order_by(StockPurchase.id)
    rows = (q.with_for_update() if lock else q).all()
    if not rows or rows[0].dealer_id is None:
        raise FeedInventoryError("Receipt not found", 404)
    return rows


def _metadata(db, did, purchase_ids):
    if not purchase_ids:
        return {}
    return {int(a.entity_id): a.details for a in db.query(AuditLog).filter(
        AuditLog.dairy_id == did, AuditLog.action == "feed_purchase_register_line",
        AuditLog.entity_id.in_([str(x) for x in purchase_ids])).all()}


def _snapshot(p):
    return {"quantity": str(p.stock_quantity), "average": str(p.average_cost),
            "buy": str(p.purchase_price), "sell": str(p.selling_price)}


def _latest(db, did, product_id):
    return db.query(StockMovement).filter_by(dairy_id=did, product_id=product_id).order_by(StockMovement.id.desc()).first()


def _safe_to_reverse(db, did, row, meta, product=None):
    if not meta or row.voided_at is not None:
        return False
    if product is None:
        product = db.query(FeedProduct).filter_by(dairy_id=did, id=row.product_id).first()
    if not product:
        return False
    latest = _latest(db, did, row.product_id)
    return bool(latest and latest.id == meta["movement_id"] and
                all(Decimal(str(_snapshot(product)[k])) == Decimal(str(v)) for k, v in meta["after"].items() if k != "sell"))


def _new_line(db, did, uid, group, line, key):
    service = FeedInventoryService(db, did, uid)
    product = service._product(line["product_id"], lock=True)
    before = _snapshot(product)
    row, created = purchase(db, did, uid, {
        **line, "dealer_id": group["dealer_id"], "purchase_date": group["purchase_date"],
        "paid_amount": ZERO, "payment_method": None, "idempotency_key": key,
        "invoice_reference": group["receipt"]})
    if not created:
        raise FeedInventoryError("This purchase request already exists; refresh", 409)
    db.flush()
    movement = _latest(db, did, row.product_id)
    record_audit(db, did, uid, "feed_purchase_register_line", "stock_purchase", row.id,
                 {"selling_price": str(product.selling_price), "price_changed_by_purchase": line.get("selling_price") is not None, "before": before,
                  "after": _snapshot(product), "movement_id": movement.id})
    db.flush()
    return row


def receipt_summary(db, did, receipt):
    rows = _rows(db, did, receipt)
    ids = [r.id for r in rows]
    metadata = _metadata(db, did, ids)
    products = {p.id: p for p in db.query(FeedProduct).filter(
        FeedProduct.dairy_id == did, FeedProduct.id.in_([r.product_id for r in rows])).all()}
    payments = db.query(FeedDealerPayment).filter(
        FeedDealerPayment.dairy_id == did, FeedDealerPayment.dealer_id == rows[0].dealer_id,
        FeedDealerPayment.purchase_id.in_(ids)).order_by(FeedDealerPayment.paid_on, FeedDealerPayment.id).all()
    active = [r for r in rows if r.voided_at is None]
    total = sum((_money(r.quantity * r.purchase_rate) for r in active), ZERO)
    paid = sum((p.amount for p in payments), ZERO)
    lines = []
    for r in active:
        p, meta = products[r.product_id], metadata.get(r.id)
        lines.append({"id": r.id, "product_id": r.product_id, "product_name": p.product_name,
                      "unit": p.unit, "quantity": str(r.quantity), "purchase_rate": str(r.purchase_rate),
                      "selling_price": meta["selling_price"] if meta else None,
                      "amount": str(_money(r.quantity * r.purchase_rate)),
                      "editable": _safe_to_reverse(db, did, r, meta, p)})
    return {"receipt": receipt, "dealer_id": rows[0].dealer_id, "dealer_name": rows[0].supplier,
            "purchase_date": str(rows[0].purchase_date), "lines": lines, "total": str(total),
            "paid": str(paid), "due": str(max(ZERO, total-paid)), "credit": str(max(ZERO, paid-total)),
            "payments": [{"id": p.id, "paid_on": str(p.paid_on), "amount": str(p.amount), "method": p.method}
                         for p in payments]}


def confirm_batch(db, did, uid, values):
    values = dict(values)
    if values.get("payment") is None:
        values.pop("payment", None)
    _write_lock(db, did)
    key = "v516batch-" + _token(values["idempotency_key"])
    fingerprint = payload_fingerprint(values)
    old = _journal(db, did, "feed_purchase_register_batch", key)
    if old:
        _same_request(old, fingerprint)
        return {"receipts": [receipt_summary(db, did, r) for r in old.details["receipts"]]}
    rows = values["lines"]
    if not 1 <= len(rows) <= 100:
        raise FeedInventoryError("Enter 1–100 purchase rows", 422)
    groups = OrderedDict()
    for row in rows:
        valid_day(row["purchase_date"])
        if row["quantity"] <= 0 or row["purchase_rate"] < 0 or (row.get("selling_price") is not None and row["selling_price"] < 0):
            raise FeedInventoryError("Check quantity and rates", 422)
        group_id = (row["dealer_id"], row["purchase_date"])
        groups.setdefault(group_id, []).append(row)
    for (dealer_id, day), lines in groups.items():
        dealer(db, did, dealer_id, lock=True)
        if db.query(StockPurchase.id).filter_by(dairy_id=did, dealer_id=dealer_id,
                purchase_date=day, voided_at=None).first():
            raise FeedInventoryError("या व्यापाऱ्याची खरेदी या दिवशी आधीच नोंदली आहे", 409)
        if len({line["product_id"] for line in lines}) != len(lines):
            raise FeedInventoryError("Combine repeated products for the same dealer and date", 422)
    initial = values.get("payment")
    if initial:
        if len(groups) != 1:
            raise FeedInventoryError("Payment requires one dealer and date", 422)
        day = next(iter(groups))[1]
        valid_day(initial["paid_on"])
        total = sum((_money(r["quantity"]*r["purchase_rate"]) for r in rows), ZERO)
        if initial["paid_on"] < day or not ZERO < initial["amount"] <= total:
            raise FeedInventoryError("Check payment date and amount", 422)
    # Lock all products in stable order before inserting; no partial batch.
    service = FeedInventoryService(db, did, uid)
    for product_id in sorted({row["product_id"] for row in rows}):
        service._product(product_id, lock=True)
    # Keep register order even when a dealer is revisited within the batch.
    group_refs = {group_id: key + "-" + str(index) for index, group_id in enumerate(groups)}
    positions = {group_id: 0 for group_id in groups}
    receipts = list(group_refs.values())
    for row in rows:
        group_id = (row["dealer_id"], row["purchase_date"])
        receipt = group_refs[group_id]
        group = {"dealer_id": group_id[0], "purchase_date": group_id[1], "receipt": receipt}
        line = {k: row.get(k) for k in ("product_id", "quantity", "purchase_rate", "selling_price")}
        _new_line(db, did, uid, group, line, receipt + "-" + str(positions[group_id]))
        positions[group_id] += 1
    if initial:
        pay_receipt(db, did, uid, receipts[0], {**initial, "request_key": key+"-initial-payment"})
    record_audit(db, did, uid, "feed_purchase_register_batch", "purchase_batch", key,
                 {"fingerprint": fingerprint, "receipts": receipts})
    db.flush()
    return {"receipts": [receipt_summary(db, did, r) for r in receipts]}


def reverse_purchase(db, did, uid, row, reason, *, preserve_selling_rate=False):
    """Void a v516 arrival only while its exact stock snapshot is intact."""
    if row.voided_at is not None:
        return row
    if row.dealer_id:
        dealer(db, did, row.dealer_id, lock=True)
    service = FeedInventoryService(db, did, uid)
    product = service._product(row.product_id, lock=True, active=False)
    meta = _metadata(db, did, [row.id]).get(row.id)
    if not _safe_to_reverse(db, did, row, meta, product):
        raise FeedInventoryError("Stock or rates changed after this purchase; reconcile inventory before correcting", 409)
    # An independent rate edit is authoritative, even if the catalog later
    # returned to the same numeric rate as the original purchase snapshot.
    purchase_audit = db.query(AuditLog.id).filter_by(dairy_id=did,
        action="feed_purchase_register_line", entity_id=str(row.id)).scalar()
    independent_rate_edit = purchase_audit is not None and db.query(AuditLog.id).filter(
        AuditLog.dairy_id == did, AuditLog.action == "feed_selling_rate_changed",
        AuditLog.entity_id == str(row.product_id), AuditLog.id > purchase_audit).first() is not None
    old = meta["before"]
    product.stock_quantity = Decimal(old["quantity"])
    product.average_cost = Decimal(old["average"])
    product.purchase_price = Decimal(old["buy"])
    # Legacy corrections may restore their own price only if no independent rate changed.
    if (not preserve_selling_rate and not independent_rate_edit and meta.get("price_changed_by_purchase", True)
            and product.selling_price == Decimal(meta["after"]["sell"])):
        product.selling_price = Decimal(old["sell"])
    row.voided_at = datetime.now(timezone.utc)
    row.voided_by = uid
    row.void_reason = reason
    db.add(StockMovement(dairy_id=did, product_id=row.product_id, movement_type="adjustment",
                         quantity_delta=-row.quantity, unit_cost=row.purchase_rate,
                         reference_type="stock_purchase", reference_id=row.id,
                         reason="purchase_void", created_by=uid))
    record_audit(db, did, uid, "feed_purchase_voided", "stock_purchase", row.id,
                 {"reason": reason, "dealer_id": row.dealer_id, "payment_preserved": True})
    db.flush()
    return row


def correct_receipt(db, did, uid, receipt, values):
    values = dict(values)
    preserve_selling_rate = values.get("preserve_selling_rate", False)
    if not preserve_selling_rate:
        values.pop("preserve_selling_rate", None)  # old retry fingerprints remain identical
    additions = values.get("additions") or []
    if not additions:
        values.pop("additions", None)
    _write_lock(db, did)
    key = "v516correction-" + _token(values["idempotency_key"])
    fingerprint = payload_fingerprint({"receipt": receipt, **values})
    old = _journal(db, did, "feed_purchase_register_correction", key)
    if old:
        _same_request(old, fingerprint)
        return receipt_summary(db, did, receipt)
    rows = _rows(db, did, receipt, lock=True)
    if not receipt.startswith("v516batch-"):
        raise FeedInventoryError("Legacy purchase has no original selling-rate snapshot", 409)
    active = {r.id: r for r in rows if r.voided_at is None}
    changes = values["changes"]
    ids = [c["id"] for c in changes]
    if len(ids) != len(set(ids)) or not (ids or additions) or any(i not in active for i in ids):
        raise FeedInventoryError("Purchase changed; reload the receipt", 409)
    future_products = [r.product_id for i, r in active.items() if i not in ids]
    products = set(r.product_id for r in active.values())
    for c in changes:
        if c["delete"] == (c["line"] is not None):
            raise FeedInventoryError("Choose a correction or cancellation", 422)
        if c["line"]:
            line = c["line"]
            if line["quantity"] <= 0 or line["purchase_rate"] < 0 or (line.get("selling_price") is not None and line["selling_price"] < 0):
                raise FeedInventoryError("Check quantity and rates", 422)
            future_products.append(line["product_id"])
            products.add(line["product_id"])
    for line in additions:
        if line["quantity"] <= 0 or line["purchase_rate"] < 0 or (line.get("selling_price") is not None and line["selling_price"] < 0):
            raise FeedInventoryError("Check quantity and rates", 422)
        future_products.append(line["product_id"])
        products.add(line["product_id"])
    if len(future_products) > 100:
        raise FeedInventoryError("Maximum 100 purchase rows", 422)
    if len(future_products) != len(set(future_products)):
        raise FeedInventoryError("Combine repeated products on this receipt", 422)
    dealer(db, did, rows[0].dealer_id, lock=True)
    service = FeedInventoryService(db, did, uid)
    for pid in sorted(products):
        service._product(pid, lock=True, active=False)
    # Preflight all rows before changing stock. Old receipts and actual payments remain.
    meta = _metadata(db, did, ids)
    if any(not _safe_to_reverse(db, did, active[i], meta.get(i)) for i in ids):
        raise FeedInventoryError("Stock or rates changed after this purchase; reconcile inventory before correcting", 409)
    group = {"receipt": receipt, "dealer_id": rows[0].dealer_id, "purchase_date": rows[0].purchase_date}
    for c in changes:
        reverse_purchase(db, did, uid, active[c["id"]], "Register correction" if c["line"] else "Register cancellation",
                         preserve_selling_rate=preserve_selling_rate or (c["line"] is not None and c["line"].get("selling_price") is None))
    for pos, c in enumerate(changes):
        if c["line"]:
            _new_line(db, did, uid, group, {**c["line"], **({"selling_price": None} if preserve_selling_rate else {})}, key + "-" + str(pos))
    for pos, line in enumerate(additions):
        _new_line(db, did, uid, group, {**line, **({"selling_price": None} if preserve_selling_rate else {})}, key + "-add-" + str(pos))
    record_audit(db, did, uid, "feed_purchase_register_correction", "purchase_receipt", key,
                 {"fingerprint": fingerprint, "receipt": receipt, "replaced": ids})
    db.flush()
    return receipt_summary(db, did, receipt)


def pay_receipt(db, did, uid, receipt, values):
    _write_lock(db, did)
    rows = _rows(db, did, receipt, lock=True)
    d = rows[0].dealer_id
    # The first original line remains an immutable anchor even after correction/void.
    anchor = rows[0].id
    prior = db.query(FeedDealerPayment).filter_by(dairy_id=did, request_key=values["request_key"]).first()
    if not prior:
        summary = receipt_summary(db, did, receipt)
        if values["paid_on"] < rows[0].purchase_date:
            raise FeedInventoryError("Payment date cannot precede this purchase", 422)
        if values["amount"] > Decimal(summary["due"]):
            raise FeedInventoryError("Payment exceeds receipt balance; record advance separately", 422)
    payment(db, did, uid, d, values["paid_on"], values["amount"], values["method"], values["request_key"], anchor)
    return receipt_summary(db, did, receipt)


def allocate_dealer_payment(db, did, uid, dealer_id, values):
    _write_lock(db, did)
    dealer(db, did, dealer_id, lock=True)
    valid_day(values["paid_on"])
    amount = _money(values["amount"])
    if amount <= 0:
        raise FeedInventoryError("Check payment amount", 422)
    key = "v519allocation-" + _token(values["request_key"])
    fingerprint = payload_fingerprint({"dealer_id": dealer_id, **values})
    old = _journal(db, did, "feed_dealer_payment_allocation", key)
    if old:
        _same_request(old, fingerprint)
        return old.details["result"]
    rows = db.query(StockPurchase).filter(
        StockPurchase.dairy_id == did, StockPurchase.dealer_id == dealer_id,
        StockPurchase.purchase_date <= values["paid_on"]).order_by(
        StockPurchase.purchase_date, StockPurchase.id).all()
    groups = OrderedDict()
    for row in rows:
        ref = row.invoice_reference
        group = ref if RECEIPT_RE.fullmatch(ref or "") else f"legacy-{row.id}"
        groups.setdefault(group, []).append(row)
    paid_by_id = {}
    for p in db.query(FeedDealerPayment).filter_by(dairy_id=did, dealer_id=dealer_id).all():
        if p.purchase_id is not None:
            paid_by_id[p.purchase_id] = paid_by_id.get(p.purchase_id, ZERO) + p.amount
    left = amount
    payments = []
    for group in groups.values():
        total = sum((_money(x.quantity*x.purchase_rate) for x in group if x.voided_at is None), ZERO)
        paid = sum((paid_by_id.get(x.id, ZERO) for x in group), ZERO)
        allocated = min(left, max(ZERO, total-paid))
        if allocated:
            p = payment(db, did, uid, dealer_id, values["paid_on"], allocated, values["method"],
                        key + "-" + str(len(payments)), group[0].id)
            payments.append({"id": p.id, "purchase_id": group[0].id, "amount": str(allocated)})
            left -= allocated
        if not left:
            break
    if left:
        p = payment(db, did, uid, dealer_id, values["paid_on"], left, values["method"], key+"-balance")
        payments.append({"id": p.id, "purchase_id": None, "amount": str(left)})
    result = {"payments": payments, "total": str(amount)}
    record_audit(db, did, uid, "feed_dealer_payment_allocation", "feed_dealer", key,
                 {"fingerprint": fingerprint, "result": result})
    db.flush()
    return result


def dealer_receipt_history(db, did, dealer_id, end, before=None):
    # Page by whole purchasing dates, never split a receipt across pages.
    valid_day(end)
    dealer(db, did, dealer_id)
    dates = db.query(StockPurchase.purchase_date).filter_by(dairy_id=did, dealer_id=dealer_id).filter(
        StockPurchase.purchase_date <= end)
    if before is not None:
        dates = dates.filter(StockPurchase.purchase_date < before)
    days = [d for (d,) in dates.distinct().order_by(StockPurchase.purchase_date.desc()).limit(31).all()]
    if not days:
        return {"receipts": [], "rows": [], "count": 0, "total": "0", "next_before": None}
    result = purchase_calendar(db, did, days[min(29,len(days)-1)], days[0],
                               detail=True, dealer_id=dealer_id, allow_long=True)
    result["next_before"] = str(days[29]) if len(days) > 30 else None
    return result


def purchase_calendar(db, did, start, end, *, detail=False, dealer_id=None, allow_long=False):
    """Bounded, tenant-scoped receipt calendar; payments are attributed only
    by their original purchase link, never by dealer/date matching."""
    valid_day(end)
    if start > end or (not allow_long and (end - start).days > 34):
        raise FeedInventoryError("Choose 1–35 days", 422)
    query = db.query(StockPurchase).filter(
        StockPurchase.dairy_id == did, StockPurchase.purchase_date >= start,
        StockPurchase.purchase_date <= end)
    if dealer_id is not None:
        query = query.filter(StockPurchase.dealer_id == dealer_id)
    rows = query.order_by(StockPurchase.purchase_date.desc(), StockPurchase.id.desc()).all()
    buckets = OrderedDict()
    for row in rows:
        ref = row.invoice_reference
        key = ref if row.dealer_id and RECEIPT_RE.fullmatch(ref or "") else f"legacy-{row.id}"
        buckets.setdefault(key, []).append(row)
    by_day = {}
    receipts = []
    payments = {}
    if detail and rows:
        from sqlalchemy import func
        # Date predicate in a subquery avoids huge IN lists on SQLite.
        ids = db.query(StockPurchase.id).filter(
            StockPurchase.dairy_id == did, StockPurchase.purchase_date >= start,
            StockPurchase.purchase_date <= end)
        if dealer_id is not None:
            ids = ids.filter(StockPurchase.dealer_id == dealer_id)
        payments = dict(db.query(FeedDealerPayment.purchase_id, func.sum(FeedDealerPayment.amount)).filter(
            FeedDealerPayment.dairy_id == did, FeedDealerPayment.purchase_id.in_(ids)
        ).group_by(FeedDealerPayment.purchase_id).all())
    product_names = {p.id: p.product_name for p in db.query(FeedProduct).filter_by(dairy_id=did)} if detail else {}
    for key, group in buckets.items():
        active = [r for r in group if r.voided_at is None]
        total = sum((_money(r.quantity * r.purchase_rate) for r in active), ZERO)
        row = group[0]
        day = str(row.purchase_date)
        if active:
            summary = by_day.setdefault(day, {"date": day, "count": 0, "amount": ZERO})
            summary["count"] += 1
            summary["amount"] += total
        if detail:
            paid = sum((payments.get(r.id, ZERO) for r in group), ZERO)
            receipts.append({"receipt": key if not key.startswith("legacy-") else None,
                             "legacy_id": row.id if key.startswith("legacy-") else None,
                             "dealer_id": row.dealer_id, "dealer_name": row.supplier,
                             "purchase_date": day, "count": len(active), "voided": not active,
                             "items": [{"name": product_names.get(r.product_id, ""), "quantity": str(r.quantity)} for r in active],
                             "total": str(total), "paid": str(paid),
                             "due": str(max(ZERO, total - paid)), "credit": str(max(ZERO, paid - total))})
    result = {"rows": [{**r, "amount": str(r["amount"])} for r in by_day.values()],
              "count": sum(r["count"] for r in by_day.values()),
              "total": str(sum((r["amount"] for r in by_day.values()), ZERO))}
    if detail:
        result["receipts"] = receipts
    return result


def correct_payment(db, did, uid, receipt, values):
    """Correct the existing payment, never insert a second financial posting."""
    _write_lock(db, did)
    key = "v522payment-" + _token(values["request_key"])
    fingerprint = payload_fingerprint({"receipt": receipt, **values})
    old = _journal(db, did, "feed_receipt_payment_correction", key)
    if old:
        _same_request(old, fingerprint)
        return receipt_summary(db, did, receipt)
    rows = _rows(db, did, receipt, lock=True)
    p = db.query(FeedDealerPayment).filter(FeedDealerPayment.dairy_id==did,
        FeedDealerPayment.dealer_id==rows[0].dealer_id,
        FeedDealerPayment.purchase_id.in_([r.id for r in rows]),
        FeedDealerPayment.id==values["payment_id"]).with_for_update().first()
    if not p:
        raise FeedInventoryError("Payment not found", 404)
    before = {"paid_on":p.paid_on, "amount":p.amount, "method":p.method}
    if before != values["expected"]:
        raise FeedInventoryError("Payment changed elsewhere; reload", 409)
    valid_day(values["paid_on"])
    due = Decimal(receipt_summary(db,did,receipt)["due"])
    if values["paid_on"] < rows[0].purchase_date or not ZERO < values["amount"] <= due+p.amount:
        raise FeedInventoryError("Check payment date and amount", 422)
    p.amount, p.method, p.paid_on = _money(values["amount"]), values["method"], values["paid_on"]
    record_audit(db,did,uid,"feed_receipt_payment_correction","dealer_payment",key,
        {"fingerprint":fingerprint,"payment_id":p.id,"receipt":receipt,
         "before":{k:str(v) for k,v in before.items()},
         "after":{k:str(values[k]) for k in before}})
    db.flush()
    return receipt_summary(db,did,receipt)

def change_dealer_payment(db, did, uid, dealer_id, values):
    """Correct the complete logical transaction atomically; keep an audit and
    idempotency journal. A stale screen cannot edit a newer posting."""
    _write_lock(db,did)
    dealer(db,did,dealer_id,lock=True)
    key="v538payment-"+_token(values["request_key"])
    fingerprint=payload_fingerprint({"dealer_id":dealer_id,**values})
    previous=_journal(db,did,"feed_dealer_payment_correction",key)
    if previous:
        _same_request(previous,fingerprint)
        return previous.details["result"]
    query=db.query(FeedDealerPayment).filter_by(dairy_id=did,dealer_id=dealer_id)
    transaction=values["transaction_key"]
    grouped=re.fullmatch(r"v519allocation-[0-9a-f]{40}",transaction)
    if grouped:
        rows=[r for r in query.with_for_update().all() if re.fullmatch(re.escape(transaction)+r"-(?:[0-9]+|balance)",r.request_key)]
    elif re.fullmatch(r"payment-[0-9]+",transaction):
        rows=query.filter_by(id=int(transaction.split("-")[1])).with_for_update().all()
        if rows and re.fullmatch(r"v519allocation-[0-9a-f]{40}-(?:[0-9]+|balance)",rows[0].request_key):
            raise FeedInventoryError("Correct the entire payment transaction",409)
    else:
        raise FeedInventoryError("Payment not found",404)
    before=[{"id":r.id,"amount":r.amount,"date":r.paid_on,"method":r.method} for r in rows]
    if not rows or sorted(before,key=lambda r:r["id"])!=sorted(values["expected"],key=lambda r:r["id"]):
        raise FeedInventoryError("Payment changed elsewhere; reload",409)
    audit_before=[{**{k:str(v) for k,v in b.items()},"purchase_id":r.purchase_id,"request_key":r.request_key} for b,r in zip(before,rows)]
    method=rows[0].method
    if not values["delete"]:
        if values["paid_on"] is None or values["amount"] is None:
            raise FeedInventoryError("Check payment date and amount",422)
        valid_day(values["paid_on"])
    if grouped or values["delete"]:
        for row in rows:
            record_audit(db,did,uid,"feed_dealer_payment_removed","dealer_payment",sha256(row.request_key.encode()).hexdigest(),{"payment_id":row.id,"dealer_id":dealer_id})
            db.delete(row)
        db.flush()
        result={"deleted":True} if values["delete"] else allocate_dealer_payment(db,did,uid,dealer_id,{
            "paid_on":values["paid_on"],"amount":values["amount"],"method":method,"request_key":key})
    else:
        row=rows[0]
        if row.purchase_id:
            purchase_row=db.get(StockPurchase,row.purchase_id)
            if purchase_row and values["paid_on"]<purchase_row.purchase_date:
                raise FeedInventoryError("Payment cannot predate its purchase",422)
        row.paid_on=values["paid_on"]
        row.amount=_money(values["amount"])
        result={"id":row.id,"total":str(row.amount)}
    record_audit(db,did,uid,"feed_dealer_payment_correction","feed_dealer",key,{
        "fingerprint":fingerprint,"transaction":transaction,"before":audit_before,
        "after":{"deleted":values["delete"],"amount":str(values["amount"]),"date":str(values["paid_on"])},
        "result":result})
    db.flush()
    return result
