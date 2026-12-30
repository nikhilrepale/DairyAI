from datetime import date
from decimal import Decimal
import re
from pydantic import BaseModel, Field

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import FeedProduct
from ..schemas import (
    FeedProductIn, FeedProductUpdate, FeedSaleIn, StockAdjustmentIn, StockPurchaseIn,
)
from ..security import OwnerManagerDep, TenantDep
from ..services.audit import record_audit
from ..services.feed_inventory import (
    FeedInventoryError, FeedInventoryService, payload_fingerprint,
)

router = APIRouter(prefix="/api/feed", tags=["feed inventory"])


def _service(db: Session, context) -> FeedInventoryService:
    return FeedInventoryService(db, context.dairy.id, context.user.id)


def _commit(db: Session):
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Request conflicts with existing inventory data") from exc


def _handle(error: FeedInventoryError):
    raise HTTPException(error.status_code, str(error)) from error


@router.get("/dashboard")
def inventory_dashboard(context: TenantDep, db: Session = Depends(get_db)):
    return _service(db, context).dashboard()


@router.get("/products")
def list_products(
    context: TenantDep,
    active_only: bool = True,
    db: Session = Depends(get_db),
):
    query = db.query(FeedProduct).filter_by(dairy_id=context.dairy.id)
    if active_only:
        query = query.filter(FeedProduct.active.is_(True))
    products = query.order_by(FeedProduct.product_name).all()
    from ..services.feed_preferences import recent_product_counts
    counts = recent_product_counts(db, context.dairy.id)
    return [{**FeedInventoryService._product_payload(product), "sales_count": counts.get(product.id, 0)}
            for product in products]


@router.post("/products", status_code=201)
def create_product(
    body: FeedProductIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    try:
        product = _service(db, context).create_product(body.model_dump())
        record_audit(
            db, context.dairy.id, context.user.id, "feed_product_created",
            "feed_product", product.id, body.model_dump(mode="json"),
        )
        _commit(db)
        return {"id": product.id, "message": "Feed product created"}
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.put("/products/{product_id}")
def update_product(
    product_id: int,
    body: FeedProductUpdate,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    try:
        product = _service(db, context).update_product(product_id, body.model_dump())
        record_audit(
            db, context.dairy.id, context.user.id, "feed_product_updated",
            "feed_product", product.id, body.model_dump(mode="json"),
        )
        _commit(db)
        return {"message": "Feed product updated"}
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.post("/purchases", status_code=201)
def add_stock_purchase(
    body: StockPurchaseIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    payload = body.model_dump(mode="json")
    try:
        purchase, created = _service(db, context).purchase(
            body.model_dump(), payload_fingerprint(payload)
        )
        _commit(db)
        return {"id": purchase.id, "created": created, "message": "Stock purchase recorded"}
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get("/purchases")
def list_stock_purchases(
    context: TenantDep,
    limit: int = Query(default=100, ge=1, le=500),
    start_date: date | None = None,
    end_date: date | None = None,
    product_id: int | None = Query(default=None, gt=0),
    offset: int = Query(default=0, ge=0, le=100000),
    db: Session = Depends(get_db),
):
    if start_date and end_date and start_date > end_date:
        raise HTTPException(422, "Invalid purchase date range")
    return _service(db, context).purchase_history(limit, start_date, end_date, product_id, offset)


@router.get("/purchases/{purchase_id}")
def read_stock_purchase(purchase_id: int, context: OwnerManagerDep, db: Session = Depends(get_db)):
    rows = _service(db, context).purchase_history(limit=1, purchase_id=purchase_id)
    if not rows:
        raise HTTPException(404, "Purchase not found")
    return rows[0]


@router.post("/sales", status_code=201)
def create_feed_sale(
    body: FeedSaleIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    payload = body.model_dump(mode="json")
    try:
        sale, created = _service(db, context).sell(
            body.model_dump(), payload_fingerprint(payload),
            allow_price_override=context.membership.role == "OWNER",
        )
        _commit(db)
        return {
            "created": created,
            "sale": FeedInventoryService._sale_payload(sale),
        }
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get("/sales")
def list_feed_sales(
    context: TenantDep,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    return _service(db, context).sales_history(limit)


class FeedBulkSalesIn(BaseModel):
    """Up to one centre's weekly manual feed entries in a single commit."""
    sales: list[FeedSaleIn] = Field(min_length=1, max_length=250)


@router.post('/sales/bulk', status_code=201)
def create_bulk_feed_sales(body: FeedBulkSalesIn,context:OwnerManagerDep,
                           db:Session=Depends(get_db)):
    service=_service(db,context);made=[]
    try:
        keys=[s.idempotency_key for s in body.sales]
        if len(keys)!=len(set(keys)):
            raise HTTPException(422,'Each feed sale in a batch needs its own request key')
        for sale_body in body.sales:
            payload=sale_body.model_dump(mode='json')
            sale,created=service.sell(sale_body.model_dump(),payload_fingerprint(payload),
                                      allow_price_override=context.membership.role=='OWNER')
            made.append({'id':sale.id,'customer_id':sale.customer_id,'created':created})
        _commit(db)
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)
    except Exception:
        db.rollback()
        raise
    return {'count':sum(row['created'] for row in made),'sales':made}


@router.post("/adjustments", status_code=201)
def adjust_stock(
    body: StockAdjustmentIn,
    context: OwnerManagerDep,
    db: Session = Depends(get_db),
):
    payload = body.model_dump(mode="json")
    try:
        adjustment, created = _service(db, context).adjust(
            body.model_dump(), payload_fingerprint(payload)
        )
        _commit(db)
        return {
            "id": adjustment.id,
            "created": created,
            "quantity_delta": str(adjustment.quantity_delta),
            "message": "Stock adjustment recorded",
        }
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get("/movements")
def stock_movements(
    context: TenantDep,
    product_id: int | None = Query(default=None, gt=0),
    start_date: date | None = None,
    end_date: date | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    if start_date and end_date and end_date < start_date:
        raise HTTPException(400, "end_date must be on or after start_date")
    return _service(db, context).movements(product_id, start_date, end_date, limit)


@router.get("/reports/daily")
def daily_feed_sales(
    context: TenantDep,
    report_date: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
):
    report_date = report_date or date.today()
    return _service(db, context).sales_report(report_date, report_date)


@router.get("/reports/monthly")
def monthly_feed_sales(
    context: TenantDep,
    year: int = Query(ge=2000, le=2200),
    month: int = Query(ge=1, le=12),
    db: Session = Depends(get_db),
):
    first = date(year, month, 1)
    if month == 12:
        last = date(year + 1, 1, 1)
    else:
        last = date(year, month + 1, 1)
    from datetime import timedelta
    return _service(db, context).sales_report(first, last - timedelta(days=1))


@router.get("/reports/product-sales")
def product_sales_report(
    context: TenantDep,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    if end_date < start_date:
        raise HTTPException(400, "end_date must be on or after start_date")
    report = _service(db, context).sales_report(start_date, end_date)
    return {
        "start_date": report["start_date"],
        "end_date": report["end_date"],
        "product_sales": report["product_sales"],
    }


@router.get("/reports/profit")
def feed_profit_report(
    context: TenantDep,
    start_date: date,
    end_date: date,
    db: Session = Depends(get_db),
):
    if end_date < start_date:
        raise HTTPException(400, "end_date must be on or after start_date")
    report = _service(db, context).sales_report(start_date, end_date)
    return {
        "start_date": report["start_date"],
        "end_date": report["end_date"],
        "sales_total": report["total_sales"],
        "estimated_profit": report["estimated_profit"],
        "product_sales": report["product_sales"],
    }

# v513: dealer purchases and cash journal. Legacy /purchases and /stock/bulk
# remain compatible with existing clients and offline request hashes.
from typing import Literal
from decimal import Decimal
from ..models import FeedDealer, FeedDealerPayment, StockPurchase
from ..services import feed_accounts as accounts_service
from ..security import OwnerDep



# Independent catalog price worksheet. All rows validate before any update.
class FeedSellingRateRow(BaseModel):
    product_id: int = Field(gt=0)
    expected_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    selling_price: Decimal = Field(gt=0, max_digits=12, decimal_places=2)


class FeedSellingRatesIn(BaseModel):
    rates: list[FeedSellingRateRow] = Field(min_length=1, max_length=500)


@router.put("/selling-rates")
def save_selling_rates(body: FeedSellingRatesIn, context: OwnerDep, db: Session = Depends(get_db)):
    from ..services.feed_inventory import lock_feed_writes
    try:
        lock_feed_writes(db, context.dairy.id)
        service = _service(db, context)
        rows = sorted(body.rates, key=lambda r: r.product_id)
        if len({r.product_id for r in rows}) != len(rows):
            raise FeedInventoryError("Duplicate feed product", 422)
        products = [(row, service._product(row.product_id, lock=True)) for row in rows]
        for row, product in products:
            if product.selling_price not in (row.expected_price, row.selling_price):
                raise FeedInventoryError("Selling rates changed; reopen the worksheet", 409)
        for row, product in products:
            if product.selling_price == row.selling_price:
                continue
            record_audit(db, context.dairy.id, context.user.id, "feed_selling_rate_changed",
                         "feed_product", product.id, {"before": str(product.selling_price), "after": str(row.selling_price)})
            product.selling_price = row.selling_price
        _commit(db)
        return {"updated": len(rows)}
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)

class DealerIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    opening_balance: Decimal = Field(default=Decimal('0'), max_digits=14, decimal_places=2)
    opening_date: date | None = None


class DealerPurchaseIn(BaseModel):
    dealer_id: int = Field(gt=0)
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    purchase_rate: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    selling_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    purchase_date: date
    paid_amount: Decimal = Field(default=Decimal('0'), ge=0, max_digits=14, decimal_places=2)
    payment_method: Literal['CASH', 'UPI', 'BANK'] | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)


class DealerReceiptLine(BaseModel):
    product_id: int = Field(gt=0)
    quantity: Decimal = Field(gt=0, max_digits=14, decimal_places=3)
    purchase_rate: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    selling_price: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)


class DealerReceiptIn(BaseModel):
    dealer_id: int = Field(gt=0)
    purchase_date: date
    lines: list[DealerReceiptLine] = Field(min_length=1, max_length=100)
    paid_amount: Decimal = Field(default=Decimal('0'), ge=0, max_digits=14, decimal_places=2)
    payment_method: Literal['CASH', 'UPI', 'BANK'] | None = None
    idempotency_key: str = Field(min_length=8, max_length=100)


@router.post('/dealer-receipts', status_code=201)
def dealer_receipt(body: DealerReceiptIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.advance_register import lock_dairy
    try:
        lock_dairy(db, context.dairy.id)
        result = accounts_service.purchase_receipt(db, context.dairy.id, context.user.id, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


class DealerPaymentIn(BaseModel):
    paid_on: date
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: Literal['CASH', 'UPI', 'BANK', 'UNKNOWN']
    request_key: str = Field(min_length=8, max_length=100)


class PurchaseVoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


@router.get('/dealers')
def list_dealers(context: OwnerManagerDep, db: Session = Depends(get_db)):
    return [{'id': d.id, 'name': d.name} for d in db.query(FeedDealer).filter_by(
        dairy_id=context.dairy.id).order_by(FeedDealer.name).all()]


@router.post('/dealers', status_code=201)
def add_dealer(body: DealerIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    from ..services.advance_register import lock_dairy
    lock_dairy(db, context.dairy.id)
    try:
        row = accounts_service.create_dealer(db, context.dairy.id, body.name, body.opening_balance, body.opening_date)
        result = {'id': row.id, 'name': row.name}
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.post('/dealer-purchases', status_code=201)
def dealer_purchase(body: DealerPurchaseIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        from ..models import StockPurchase
        from ..services.feed_inventory import lock_feed_writes
        lock_feed_writes(db, context.dairy.id)
        values = body.model_dump()
        existing = db.query(StockPurchase.id).filter_by(dairy_id=context.dairy.id,
            idempotency_key=values['idempotency_key']).first()
        if not existing and db.query(StockPurchase.id).filter_by(dairy_id=context.dairy.id,
                dealer_id=values['dealer_id'], purchase_date=values['purchase_date'], voided_at=None).first():
            raise FeedInventoryError("या व्यापाऱ्याची खरेदी या दिवशी आधीच नोंदली आहे", 409)
        row, created = accounts_service.purchase(db, context.dairy.id, context.user.id, values)
        result = {'id': row.id, 'created': created}
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.post('/dealers/{dealer_id}/payments', status_code=201)
def dealer_payment(dealer_id: int, body: DealerPaymentIn, context: OwnerDep, db: Session = Depends(get_db)):
    try:
        row = accounts_service.payment(db, context.dairy.id, context.user.id, dealer_id, body.paid_on, body.amount, body.method, body.request_key)
        result = {'id': row.id}
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.post('/dealers/{dealer_id}/allocated-payments', status_code=201)
def allocated_dealer_payment(dealer_id: int, body: DealerPaymentIn, context: OwnerDep,
                             db: Session = Depends(get_db)):
    try:
        result = purchase_register.allocate_dealer_payment(db, context.dairy.id, context.user.id,
                                                           dealer_id, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


class DealerPaymentSnapshot(BaseModel):
    id: int
    amount: Decimal
    date: date
    method: Literal['CASH','UPI','BANK','UNKNOWN']


class DealerPaymentChange(BaseModel):
    transaction_key: str = Field(min_length=1,max_length=100)
    expected: list[DealerPaymentSnapshot] = Field(min_length=1,max_length=2000)
    request_key: str = Field(min_length=8,max_length=100)
    delete: bool = False
    paid_on: date | None = None
    amount: Decimal | None = Field(default=None,gt=0,max_digits=14,decimal_places=2)


@router.post('/dealers/{dealer_id}/payment-corrections')
def change_dealer_payment(dealer_id:int, body:DealerPaymentChange, context:OwnerDep,
                          db:Session=Depends(get_db)):
    try:
        result=purchase_register.change_dealer_payment(db,context.dairy.id,context.user.id,dealer_id,body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get('/dealers/{dealer_id}/ledger')
def dealer_ledger(dealer_id: int, start: date, end: date, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        d = accounts_service.dealer(db, context.dairy.id, dealer_id)
        summary = accounts_service.accounts(db, context.dairy.id, start, end)
    except FeedInventoryError as exc:
        _handle(exc)
    payments = db.query(FeedDealerPayment).filter(FeedDealerPayment.dairy_id==context.dairy.id,
        FeedDealerPayment.dealer_id==dealer_id, FeedDealerPayment.paid_on.between(start,end)).order_by(
        FeedDealerPayment.paid_on, FeedDealerPayment.id).all()
    arrivals = db.query(StockPurchase, FeedProduct.product_name).join(FeedProduct,
        (FeedProduct.id==StockPurchase.product_id)&(FeedProduct.dairy_id==context.dairy.id)).filter(
        StockPurchase.dairy_id==context.dairy.id, StockPurchase.dealer_id==dealer_id,
        StockPurchase.purchase_date.between(start,end)).order_by(StockPurchase.purchase_date, StockPurchase.id).all()
    dealer_summary = next(x for x in summary['dealers'] if x['id']==d.id)
    bought = sum((accounts_service._money(p.quantity*p.purchase_rate) for p, _ in arrivals if p.voided_at is None), Decimal('0'))
    paid = sum((p.amount for p in payments), Decimal('0'))
    adjustment = d.opening_balance if d.opening_date and start <= d.opening_date <= end else Decimal('0')
    opening = Decimal(dealer_summary['balance']) - bought + paid - adjustment
    # Allocation keys identify one logical payment across multiple receipt links.
    # Legacy payment keys are never grouped by date or amount.
    def transaction_key(p):
        m = re.fullmatch(r'(v519allocation-[0-9a-f]{40})-(?:[0-9]+|balance)', p.request_key or '')
        return m.group(1) if m else 'payment-' + str(p.id)
    return {'dealer': dealer_summary, 'opening_at_start': str(opening),
            'opening_adjustment': str(adjustment), 'term_purchases': str(bought),
            'term_paid': str(paid),
            'purchases': [{'id':p.id, 'date':str(p.purchase_date), 'product':name,
                'amount':str(accounts_service._money(p.quantity*p.purchase_rate)), 'voided':p.voided_at is not None,
                'receipt':p.invoice_reference if (p.invoice_reference or '').startswith(('v514receipt-', 'v516batch-')) else None,
                'quantity':str(p.quantity), 'rate':str(p.purchase_rate)}
                for p,name in arrivals],
            'payments': [{'id':p.id, 'date':str(p.paid_on), 'amount':str(p.amount), 'method':p.method,
                          'purchase_id':p.purchase_id, 'transaction_key':transaction_key(p)} for p in payments]}


@router.post('/purchases/{purchase_id}/void')
def void_purchase(purchase_id: int, body: PurchaseVoidIn, context: OwnerDep, db: Session = Depends(get_db)):
    try:
        from ..services.advance_register import lock_dairy
        lock_dairy(db, context.dairy.id)
        row = accounts_service.cancel_purchase(db, context.dairy.id, context.user.id, purchase_id, body.reason.strip())
        result = {'id': row.id, 'voided': True}
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


# v516 phased purchase register. The older single-receipt API remains unchanged.
from ..services import feed_purchase_register as purchase_register


class PurchaseRegisterLine(DealerReceiptLine):
    dealer_id: int = Field(gt=0)
    purchase_date: date


class PurchaseRegisterInitialPayment(BaseModel):
    paid_on: date
    amount: Decimal = Field(gt=0, max_digits=14, decimal_places=2)
    method: Literal['CASH', 'UPI', 'BANK']


class PurchaseRegisterBatchIn(BaseModel):
    payment: PurchaseRegisterInitialPayment | None = None
    lines: list[PurchaseRegisterLine] = Field(min_length=1, max_length=100)
    idempotency_key: str = Field(min_length=8, max_length=100)


class PurchaseRegisterCorrection(BaseModel):
    id: int = Field(gt=0)
    delete: bool = False
    line: DealerReceiptLine | None = None


class PurchaseRegisterCorrectionsIn(BaseModel):
    preserve_selling_rate: bool = False
    changes: list[PurchaseRegisterCorrection] = Field(default_factory=list, max_length=100)
    additions: list[DealerReceiptLine] = Field(default_factory=list, max_length=100)
    idempotency_key: str = Field(min_length=8, max_length=100)


@router.post('/purchase-register/batches', status_code=201)
def confirm_purchase_register(body: PurchaseRegisterBatchIn, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        if body.payment is not None and context.membership.role != "OWNER":
            raise FeedInventoryError("Only the owner can record dealer payments", 403)
        result = purchase_register.confirm_batch(db, context.dairy.id, context.user.id, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get('/purchase-register/calendar')
def purchase_register_calendar(start: date, end: date, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        return purchase_register.purchase_calendar(db, context.dairy.id, start, end)
    except FeedInventoryError as exc:
        _handle(exc)


@router.get('/purchase-register/history')
def purchase_register_history(start: date, end: date, context: OwnerManagerDep,
                              dealer_id: int | None = None, db: Session = Depends(get_db)):
    try:
        if dealer_id is not None:
            accounts_service.dealer(db, context.dairy.id, dealer_id)
        return purchase_register.purchase_calendar(db, context.dairy.id, start, end,
                                                   detail=True, dealer_id=dealer_id)
    except FeedInventoryError as exc:
        _handle(exc)


@router.get('/purchase-register/dealer-history')
def purchase_dealer_history(dealer_id: int, end: date, context: OwnerManagerDep,
                            before: date | None = None, db: Session = Depends(get_db)):
    try:
        return purchase_register.dealer_receipt_history(db, context.dairy.id, dealer_id, end, before)
    except FeedInventoryError as exc:
        _handle(exc)


@router.get('/purchase-register/day')
def purchase_register_day(day: date, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        return purchase_register.purchase_calendar(db, context.dairy.id, day, day, detail=True)
    except FeedInventoryError as exc:
        _handle(exc)


@router.get('/purchase-register/receipts/{receipt}')
def purchase_register_receipt(receipt: str, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        return purchase_register.receipt_summary(db, context.dairy.id, receipt)
    except FeedInventoryError as exc:
        _handle(exc)


@router.post('/purchase-register/receipts/{receipt}/corrections')
def correct_purchase_register(receipt: str, body: PurchaseRegisterCorrectionsIn, context: OwnerDep, db: Session = Depends(get_db)):
    try:
        result = purchase_register.correct_receipt(db, context.dairy.id, context.user.id, receipt, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.post('/purchase-register/receipts/{receipt}/payments', status_code=201)
def pay_purchase_register(receipt: str, body: DealerPaymentIn, context: OwnerDep, db: Session = Depends(get_db)):
    try:
        result = purchase_register.pay_receipt(db, context.dairy.id, context.user.id, receipt, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


class PurchasePaymentSnapshot(PurchaseRegisterInitialPayment):
    method: Literal['CASH', 'UPI', 'BANK', 'UNKNOWN']


class PurchasePaymentCorrection(DealerPaymentIn):
    payment_id: int = Field(gt=0)
    expected: PurchasePaymentSnapshot


@router.post('/purchase-register/receipts/{receipt}/payment-corrections')
def correct_purchase_payment(receipt: str, body: PurchasePaymentCorrection, context: OwnerDep, db: Session = Depends(get_db)):
    try:
        result = purchase_register.correct_payment(db, context.dairy.id, context.user.id, receipt, body.model_dump())
        _commit(db)
        return result
    except FeedInventoryError as exc:
        db.rollback()
        _handle(exc)


@router.get('/accounts')
def feed_accounts(start: date, end: date, context: OwnerManagerDep, db: Session = Depends(get_db)):
    try:
        return accounts_service.accounts(db, context.dairy.id, start, end)
    except FeedInventoryError as exc:
        _handle(exc)
