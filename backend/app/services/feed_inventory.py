import hashlib
import json
import logging
import secrets
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from ..models import (
    AuditLog, BillingPeriod, Customer, Dairy, FeedProduct, FeedSale, FeedSaleItem, LedgerEntry,
    StockAdjustment, StockMovement, StockPurchase,
)

logger = logging.getLogger(__name__)
CENT = Decimal("0.01")
THREE_PLACES = Decimal("0.001")


class FeedInventoryError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def payload_fingerprint(payload: dict) -> str:
    # Preserve hashes of queued/replayed v512 (and older) deduction sales.
    payload = dict(payload)
    for k, default in (("payment_mode", "BILL"), ("received_amount", None), ("payment_amount", None), ("auto_notify", False)):
        if payload.get(k) == default:
            payload.pop(k, None)
    if isinstance(payload.get("items"), list):
        payload["items"] = [{k: v for k, v in row.items() if k != "expected_selling_price" or v is not None} for row in payload["items"]]
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def lock_feed_writes(db, dairy_id):
    """Serialize new sales and receipt groups across owner/collector requests.
    SQLite needs an explicit outer transaction before nested savepoints.
    """
    conn = db.connection()
    if conn.dialect.name == "sqlite" and not conn.connection.driver_connection.in_transaction:
        conn.exec_driver_sql("BEGIN IMMEDIATE")
    db.query(Dairy.id).filter_by(id=dairy_id).with_for_update().one()


def duplicate_feed_sale(db, dairy_id, farmer_id, day, product_ids, exclude_sale=None):
    q = db.query(FeedSale.id).join(FeedSaleItem, FeedSaleItem.sale_id == FeedSale.id).filter(
        FeedSale.dairy_id == dairy_id, FeedSaleItem.dairy_id == dairy_id,
        FeedSale.customer_id == farmer_id, FeedSale.sale_date == day,
        FeedSale.voided_at.is_(None), FeedSaleItem.product_id.in_(product_ids))
    if exclude_sale is not None:
        q = q.filter(FeedSale.id != exclude_sale)
    return q.first() is not None


def _money(value: Decimal) -> Decimal:
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def _quantity(value: Decimal) -> Decimal:
    return Decimal(value).quantize(THREE_PLACES, rounding=ROUND_HALF_UP)


def payment_payload(sale):
    """Receipt amounts with backward-compatible defaults."""
    return {"received_amount": str(_money(sale.paid_amount)),
            "bill_amount": str(_money(sale.bill_amount)),
            "cash_amount": str(_money(sale.paid_amount if sale.payment_mode == "CASH" else 0)),
            "upi_amount": str(_money(sale.paid_amount if sale.payment_mode == "UPI" else 0)),
            "unclassified_amount": str(_money(sale.paid_amount if sale.payment_mode == "RECEIVED" else 0))}


def payment_line_payload(sale, item):
    # Allocate paid cents across lines by cumulative proportion, exactly summing
    # to the receipt payment even when individual line amounts round.
    paid = previous = Decimal("0")
    for line in sorted(sale.items, key=lambda x: x.id):
        paid += line.line_total
        allocated = _money(paid * sale.paid_amount / sale.total_amount) if sale.total_amount else Decimal("0")
        if line.id == item.id:
            amount = allocated - previous
            return {"line_received_amount": str(amount),
                    "line_bill_amount": str(_money(line.line_total - amount))}
        previous = allocated
    return {"line_received_amount": "0.00", "line_bill_amount": str(item.line_total)}


class FeedInventoryService:
    """Transactional feed inventory workflows and dairy-scoped reports."""

    def __init__(self, db: Session, dairy_id: int, user_id: int):
        self.db = db
        self.dairy_id = dairy_id
        self.user_id = user_id

    def create_product(self, values: dict) -> FeedProduct:
        values = dict(values)
        # Internal catalog code must not be a repeated manual task for the dairy owner.
        # Twelve random hexadecimal digits keep collision probability negligible;
        # the existing dairy+code database constraint remains authoritative.
        values["product_code"] = (values.get("product_code") or "FD-" + secrets.token_hex(6).upper())
        product = FeedProduct(dairy_id=self.dairy_id, **values)
        self.db.add(product)
        try:
            self.db.flush()
        except IntegrityError as exc:
            raise FeedInventoryError("Product code already exists in this dairy", 409) from exc
        return product

    def update_product(self, product_id: int, values: dict) -> FeedProduct:
        product = self._product(product_id, lock=True, active=False)
        if values.get("active") is False and product.stock_quantity > 0:
            raise FeedInventoryError(
                "A product with available stock cannot be deactivated", 409
            )
        if values.get("unit") != product.unit and product.stock_quantity > 0:
            raise FeedInventoryError(
                "A product unit cannot change while stock is available", 409
            )
        for field, value in values.items():
            setattr(product, field, value)
        try:
            self.db.flush()
        except IntegrityError as exc:
            raise FeedInventoryError("Product code already exists in this dairy", 409) from exc
        return product

    def purchase(self, values: dict, payload_hash: str) -> tuple[StockPurchase, bool]:
        existing = self.db.query(StockPurchase).filter_by(
            dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"]
        ).first()
        if existing:
            self._check_payload(existing.payload_hash, payload_hash)
            return existing, False

        try:
            with self.db.begin_nested():
                product = self._product(values["product_id"], lock=True)
                quantity = _quantity(values["quantity"])
                rate = _money(values["purchase_rate"])
                purchase = StockPurchase(
                    dairy_id=self.dairy_id,
                    product_id=product.id,
                    quantity=quantity,
                    purchase_rate=rate,
                    supplier=values["supplier"].strip(),
                    dealer_id=values.get("dealer_id"),
                    purchase_date=values["purchase_date"],
                    invoice_reference=values.get("invoice_reference", "").strip(),
                    idempotency_key=values["idempotency_key"],
                    payload_hash=payload_hash,
                    created_by=self.user_id,
                )
                self.db.add(purchase)
                self.db.flush()

                old_quantity = _quantity(product.stock_quantity)
                new_quantity = old_quantity + quantity
                old_value = old_quantity * _money(product.average_cost)
                product.average_cost = _money((old_value + quantity * rate) / new_quantity)
                product.stock_quantity = new_quantity
                product.purchase_price = rate
                self.db.add(StockMovement(
                    dairy_id=self.dairy_id,
                    product_id=product.id,
                    movement_type="purchase",
                    quantity_delta=quantity,
                    unit_cost=rate,
                    reference_type="stock_purchase",
                    reference_id=purchase.id,
                    created_by=self.user_id,
                ))
                self._audit(
                    "stock_purchased", "stock_purchase", purchase.id,
                    {"product_id": product.id, "quantity": str(quantity), "rate": str(rate),
                     "supplier": purchase.supplier, "invoice_reference": purchase.invoice_reference},
                )
                self.db.flush()
            return purchase, True
        except IntegrityError as exc:
            duplicate = self.db.query(StockPurchase).filter_by(
                dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"]
            ).first()
            if duplicate:
                self._check_payload(duplicate.payload_hash, payload_hash)
                return duplicate, False
            raise FeedInventoryError("Product code or stock purchase conflicts with existing data", 409) from exc

    def sell(
        self,
        values: dict,
        payload_hash: str,
        allow_price_override: bool,
    ) -> tuple[FeedSale, bool]:
        lock_feed_writes(self.db, self.dairy_id)
        existing = (
            self.db.query(FeedSale)
            .options(joinedload(FeedSale.items).joinedload(FeedSaleItem.product))
            .filter_by(dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"])
            .first()
        )
        if existing:
            self._check_payload(existing.payload_hash, payload_hash)
            return existing, False

        try:
            with self.db.begin_nested():
                locked_period = self.db.query(BillingPeriod.id).filter(
                    BillingPeriod.dairy_id == self.dairy_id,
                    BillingPeriod.status == 'FINALIZED',
                    BillingPeriod.start_date <= values['sale_date'],
                    BillingPeriod.end_date >= values['sale_date']).first()
                if locked_period:
                    raise FeedInventoryError('This billing term is finalized; feed sales cannot be added', 409)
                customer = self.db.query(Customer).filter_by(
                    id=values["customer_id"], dairy_id=self.dairy_id, active=True
                ).first()
                if customer is None:
                    raise FeedInventoryError("Customer not found", 404)

                product_ids = sorted(item["product_id"] for item in values["items"])
                if duplicate_feed_sale(self.db, self.dairy_id, customer.id, values["sale_date"], product_ids):
                    raise FeedInventoryError("खाद्य आधीच नोंदले आहे", 409)
                products = (
                    self.db.query(FeedProduct)
                    .filter(
                        FeedProduct.dairy_id == self.dairy_id,
                        FeedProduct.id.in_(product_ids),
                        FeedProduct.active.is_(True),
                    )
                    .order_by(FeedProduct.id)
                    .with_for_update()
                    .all()
                )
                if len(products) != len(product_ids):
                    raise FeedInventoryError("One or more feed products were not found or are inactive", 404)
                products_by_id = {product.id: product for product in products}

                sale_lines = []
                total = Decimal("0")
                for requested in values["items"]:
                    product = products_by_id[requested["product_id"]]
                    quantity = _quantity(requested["quantity"])
                    if requested.get("selling_price") is not None and not allow_price_override:
                        raise FeedInventoryError("Only a dairy owner can override a sale price", 403)
                    quoted = requested.get("expected_selling_price")
                    if quoted is not None and _money(quoted) != _money(product.selling_price):
                        raise FeedInventoryError("Feed selling rate changed; review the entry and retry", 409)
                    if quoted is not None and _money(product.selling_price) <= 0:
                        raise FeedInventoryError("Set the feed selling rate before recording a sale", 422)
                    selling_price = _money(
                        requested["selling_price"]
                        if requested.get("selling_price") is not None
                        else product.selling_price
                    )
                    if _quantity(product.stock_quantity) < quantity:
                        raise FeedInventoryError(
                            f"Insufficient stock for {product.product_name}; available "
                            f"{product.stock_quantity} {product.unit}",
                            409,
                        )
                    line_total = _money(quantity * selling_price)
                    cost = _money(product.average_cost)
                    sale_lines.append((product, quantity, selling_price, cost, line_total))
                    total += line_total

                mode = values.get("payment_mode", "BILL")
                selected = values.get("payment_amount")
                if selected is None:
                    # Preserve all legacy paid/deduction request and replay rules.
                    if mode != "BILL" and values.get("received_amount") != _money(total):
                        raise FeedInventoryError("Sale price changed or amount received differs; review before saving", 409)
                    received = None
                else:
                    selected = _money(selected)
                    if selected < 0 or selected > _money(total):
                        raise FeedInventoryError("Payment amount must be between zero and sale total", 422)
                    received = _money(total) - selected if mode == "BILL" else selected
                    # Selecting a partial deduction means the remainder was received in cash.
                    mode = (mode if mode in ("UPI", "RECEIVED") else "CASH") if received else "BILL"
                sale = FeedSale(
                    payment_mode=mode,
                    received_amount=received,
                    dairy_id=self.dairy_id,
                    customer_id=customer.id,
                    sale_date=values["sale_date"],
                    total_amount=_money(total),
                    idempotency_key=values["idempotency_key"],
                    payload_hash=payload_hash,
                    notice_state="PENDING",
                    created_by=self.user_id,
                )
                self.db.add(sale)
                self.db.flush()

                for product, quantity, selling_price, cost, line_total in sale_lines:
                    product.stock_quantity = _quantity(product.stock_quantity) - quantity
                    item = FeedSaleItem(
                        dairy_id=self.dairy_id,
                        sale_id=sale.id,
                        product_id=product.id,
                        quantity=quantity,
                        selling_price=selling_price,
                        purchase_cost=cost,
                        line_total=line_total,
                    )
                    self.db.add(item)
                    self.db.flush()
                    self.db.add(StockMovement(
                        dairy_id=self.dairy_id,
                        product_id=product.id,
                        movement_type="sale",
                        quantity_delta=-quantity,
                        unit_cost=cost,
                        reference_type="feed_sale_item",
                        reference_id=item.id,
                        created_by=self.user_id,
                    ))

                ledger_entry = LedgerEntry(
                    dairy_id=self.dairy_id,
                    customer_id=customer.id,
                    entry_type="feed_debit",
                    amount=-sale.bill_amount,
                    description=f"Feed sale #{sale.id}",
                    reference=f"feed-sale-{sale.id}",
                    entry_date=sale.sale_date,
                )
                if sale.bill_amount or mode == "BILL":
                    self.db.add(ledger_entry)
                if values.get("auto_notify"):
                    from .feed_notifications import notify_feed_sale
                    notify_feed_sale(self.db, sale)
                self._audit(
                    "feed_sale_created", "feed_sale", sale.id,
                    {"customer_id": customer.id, "total_amount": str(sale.total_amount),
                     "item_count": len(sale_lines)},
                )
                self.db.flush()
            return sale, True
        except IntegrityError as exc:
            duplicate = self.db.query(FeedSale).filter_by(
                dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"]
            ).first()
            if duplicate:
                self._check_payload(duplicate.payload_hash, payload_hash)
                return duplicate, False
            raise FeedInventoryError("Feed sale conflicts with existing data", 409) from exc

    def adjust(self, values: dict, payload_hash: str) -> tuple[StockAdjustment, bool]:
        existing = self.db.query(StockAdjustment).filter_by(
            dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"]
        ).first()
        if existing:
            self._check_payload(existing.payload_hash, payload_hash)
            return existing, False

        delta = _quantity(values["quantity_delta"])
        if delta == 0:
            raise FeedInventoryError("Adjustment quantity cannot be zero")
        reason = values["reason"]
        if reason in {"damaged", "expired", "supplier_return"} and delta >= 0:
            raise FeedInventoryError(f"{reason} adjustments must reduce stock")
        if reason == "customer_return" and delta <= 0:
            raise FeedInventoryError("Customer returns must increase stock")

        try:
            with self.db.begin_nested():
                product = self._product(values["product_id"], lock=True)
                if delta < 0 and _quantity(product.stock_quantity) < abs(delta):
                    raise FeedInventoryError("Adjustment would make stock negative", 409)
                adjustment = StockAdjustment(
                    dairy_id=self.dairy_id,
                    product_id=product.id,
                    quantity_delta=delta,
                    reason=reason,
                    note=values["note"].strip(),
                    adjustment_date=values["adjustment_date"],
                    idempotency_key=values["idempotency_key"],
                    payload_hash=payload_hash,
                    created_by=self.user_id,
                )
                self.db.add(adjustment)
                self.db.flush()
                unit_cost = _money(product.average_cost or product.purchase_price)
                if delta > 0:
                    old_quantity = _quantity(product.stock_quantity)
                    total_quantity = old_quantity + delta
                    product.average_cost = _money(
                        (old_quantity * _money(product.average_cost) + delta * unit_cost)
                        / total_quantity
                    )
                product.stock_quantity = _quantity(product.stock_quantity) + delta
                self.db.add(StockMovement(
                    dairy_id=self.dairy_id,
                    product_id=product.id,
                    movement_type="adjustment",
                    quantity_delta=delta,
                    unit_cost=unit_cost,
                    reference_type="stock_adjustment",
                    reference_id=adjustment.id,
                    reason=reason,
                    created_by=self.user_id,
                ))
                self._audit(
                    "stock_adjusted", "stock_adjustment", adjustment.id,
                    {"product_id": product.id, "quantity_delta": str(delta),
                     "reason": reason, "note": adjustment.note},
                )
                self.db.flush()
            return adjustment, True
        except IntegrityError as exc:
            duplicate = self.db.query(StockAdjustment).filter_by(
                dairy_id=self.dairy_id, idempotency_key=values["idempotency_key"]
            ).first()
            if duplicate:
                self._check_payload(duplicate.payload_hash, payload_hash)
                return duplicate, False
            raise FeedInventoryError("Stock adjustment conflicts with existing data", 409) from exc

    def dashboard(self) -> dict:
        products = self.db.query(FeedProduct).filter_by(
            dairy_id=self.dairy_id, active=True
        ).order_by(FeedProduct.product_name).all()
        rows = [self._product_payload(product) for product in products]
        return {
            "products": rows,
            "total_inventory_value": str(sum(
                (_money(product.stock_quantity * product.average_cost) for product in products),
                Decimal("0"),
            )),
            "low_stock_alerts": [row for row in rows if row["low_stock"]],
        }

    def purchase_history(self, limit: int = 100, start_date: date | None = None,
                         end_date: date | None = None, product_id: int | None = None,
                         offset: int = 0, purchase_id: int | None = None) -> list[dict]:
        query = (self.db.query(StockPurchase, FeedProduct.product_name, FeedProduct.unit)
                 .join(FeedProduct, FeedProduct.id == StockPurchase.product_id)
                 .filter(StockPurchase.dairy_id == self.dairy_id))
        if start_date is not None:
            query = query.filter(StockPurchase.purchase_date >= start_date)
        if end_date is not None:
            query = query.filter(StockPurchase.purchase_date <= end_date)
        if product_id is not None:
            query = query.filter(StockPurchase.product_id == product_id)
        if purchase_id is not None:
            query = query.filter(StockPurchase.id == purchase_id)
        rows = query.order_by(StockPurchase.purchase_date.desc(), StockPurchase.id.desc()).offset(offset).limit(limit).all()
        return [
            {
                "id": purchase.id, "product_id": purchase.product_id,
                "product_name": name, "unit": unit, "quantity": str(purchase.quantity),
                "purchase_rate": str(purchase.purchase_rate), "supplier": purchase.supplier,
                "purchase_date": purchase.purchase_date.isoformat(),
                "invoice_reference": purchase.invoice_reference,
                "dealer_id": purchase.dealer_id,
                "voided": purchase.voided_at is not None,
            }
            for purchase, name, unit in rows
        ]

    def sales_history(self, limit: int = 100) -> list[dict]:
        sales = (
            self.db.query(FeedSale)
            .options(joinedload(FeedSale.customer), joinedload(FeedSale.items).joinedload(FeedSaleItem.product))
            .filter(FeedSale.dairy_id == self.dairy_id)
            .order_by(FeedSale.sale_date.desc(), FeedSale.id.desc())
            .limit(limit).all()
        )
        return [self._sale_payload(sale) for sale in sales]

    def movements(self, product_id: int | None, start_date: date | None, end_date: date | None, limit: int):
        query = self.db.query(StockMovement, FeedProduct.product_name, FeedProduct.unit).join(
            FeedProduct, FeedProduct.id == StockMovement.product_id
        ).filter(StockMovement.dairy_id == self.dairy_id)
        if product_id is not None:
            query = query.filter(StockMovement.product_id == product_id)
        if start_date:
            query = query.filter(func.date(StockMovement.created_at) >= start_date.isoformat())
        if end_date:
            query = query.filter(func.date(StockMovement.created_at) <= end_date.isoformat())
        return [
            {
                "id": movement.id, "product_id": movement.product_id,
                "product_name": name, "unit": unit, "movement_type": movement.movement_type,
                "quantity_delta": str(movement.quantity_delta), "unit_cost": str(movement.unit_cost),
                "reference_type": movement.reference_type, "reference_id": movement.reference_id,
                "reason": movement.reason, "created_at": movement.created_at.isoformat(),
            }
            for movement, name, unit in query.order_by(
                StockMovement.created_at.desc(), StockMovement.id.desc()
            ).limit(limit).all()
        ]

    def sales_report(self, start_date: date, end_date: date) -> dict:
        sales = self.db.query(FeedSale).options(
            joinedload(FeedSale.customer),
            joinedload(FeedSale.items).joinedload(FeedSaleItem.product),
        ).filter(
            FeedSale.dairy_id == self.dairy_id,
            FeedSale.sale_date >= start_date,
            FeedSale.sale_date <= end_date,
            FeedSale.voided_at.is_(None),
        ).order_by(FeedSale.sale_date, FeedSale.id).all()
        product_totals: dict[int, dict] = {}
        total_sales = Decimal("0")
        estimated_profit = Decimal("0")
        for sale in sales:
            total_sales += sale.total_amount
            for item in sale.items:
                record = product_totals.setdefault(item.product_id, {
                    "product_id": item.product_id,
                    "product_name": item.product.product_name,
                    "quantity_sold": Decimal("0"),
                    "sales_total": Decimal("0"),
                    "estimated_profit": Decimal("0"),
                })
                record["quantity_sold"] += item.quantity
                record["sales_total"] += item.line_total
                record["estimated_profit"] += _money(
                    item.line_total - item.purchase_cost * item.quantity
                )
                estimated_profit += _money(item.line_total - item.purchase_cost * item.quantity)
        return {
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "sale_count": len(sales),
            "total_sales": str(_money(total_sales)),
            "estimated_profit": str(_money(estimated_profit)),
            "product_sales": [
                {key: (str(value) if isinstance(value, Decimal) else value) for key, value in row.items()}
                for row in product_totals.values()
            ],
            "sales": [self._sale_payload(sale) for sale in sales],
        }

    def _product(self, product_id: int, lock: bool = False, active: bool = True) -> FeedProduct:
        query = self.db.query(FeedProduct).filter_by(
            id=product_id, dairy_id=self.dairy_id
        )
        if active:
            query = query.filter(FeedProduct.active.is_(True))
        if lock:
            query = query.with_for_update()
        product = query.first()
        if product is None:
            raise FeedInventoryError("Feed product not found or inactive", 404)
        return product

    def _audit(self, action: str, entity_type: str, entity_id: int, details: dict):
        self.db.add(AuditLog(
            dairy_id=self.dairy_id,
            user_id=self.user_id,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details,
        ))

    @staticmethod
    def _check_payload(existing_hash: str, payload_hash: str):
        if existing_hash != payload_hash:
            raise FeedInventoryError(
                "Idempotency key was already used with a different request", 409
            )

    @staticmethod
    def _product_payload(product: FeedProduct) -> dict:
        stock = _quantity(product.stock_quantity)
        threshold = _quantity(product.low_stock_threshold)
        average_cost = _money(product.average_cost)
        return {
            "id": product.id,
            "product_name": product.product_name,
            "product_code": product.product_code,
            "category": product.category,
            "unit": product.unit,
            "available_quantity": str(stock),
            "purchase_price": str(product.purchase_price),
            "selling_price": str(product.selling_price),
            "average_cost": str(average_cost),
            "stock_value": str(_money(stock * average_cost)),
            "low_stock_threshold": str(threshold),
            "low_stock": stock <= threshold,
            "active": product.active,
        }

    @staticmethod
    def _sale_payload(sale: FeedSale) -> dict:
        return {
            "id": sale.id,
            "customer_id": sale.customer_id,
            "customer_name": sale.customer.name if sale.customer else "",
            "sale_date": sale.sale_date.isoformat(),
            "total_amount": str(sale.total_amount),
            "voided": sale.voided_at is not None,
            "notice_state": sale.notice_state, "payment_mode": sale.payment_mode,
            **payment_payload(sale),
            "refunded_on": sale.refunded_on.isoformat() if sale.refunded_on else None,
            "refund_method": sale.refund_method,
            "voided_at": sale.voided_at.isoformat() if sale.voided_at else None,
            "void_reason": sale.void_reason,
            "items": [
                {
                    "product_id": item.product_id,
                    "product_name": item.product.product_name,
                    "unit": item.product.unit,
                    "quantity": str(item.quantity),
                    "selling_price": str(item.selling_price),
                    "purchase_cost": str(item.purchase_cost),
                    "line_total": str(item.line_total),
                }
                for item in sale.items
            ],
        }
