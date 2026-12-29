"""v531: catalog rates, legacy idempotency and financial invariants."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from test_v513_feed_accounts import fx513, DAY, sell
from test_v516_purchase_register import fixtures, line
from app.models import AuditLog, FeedProduct, FeedSale, FeedDealerPayment, LedgerEntry, V3Notification, V3OutboxEvent, StockPurchase
from app.routes.feed_inventory import FeedSellingRatesIn, save_selling_rates, PurchaseRegisterBatchIn, PurchaseRegisterCorrectionsIn
from app.services.feed_inventory import FeedInventoryService, FeedInventoryError, payload_fingerprint
from app.services.feed_purchase_register import confirm_batch, correct_receipt
from app.schemas import FeedSaleIn


def context(did=1):
    return SimpleNamespace(dairy=SimpleNamespace(id=did), user=SimpleNamespace(id=1),
                           membership=SimpleNamespace(role="OWNER"))


def set_rates(db, *rates, did=1):
    return save_selling_rates(FeedSellingRatesIn(rates=[
        dict(product_id=pid, expected_price=old, selling_price=new) for pid, old, new in rates
    ]), context(did), db)


def test_price_worksheet_atomic_retry_and_historical_sale_unchanged(fx513):
    db = fx513
    fixtures(db)
    old, _ = sell(db, "v531-old-sale")
    db.commit()
    initial = db.get(FeedProduct, 1).stock_quantity
    set_rates(db, (1, "200", "225.50"), (2, "60", "75"))
    assert db.get(FeedProduct, 1).stock_quantity == initial
    assert db.get(FeedProduct, 1).purchase_price == 100
    assert db.get(FeedSale, old.id).total_amount == 400
    assert db.get(FeedSale, old.id).items[0].selling_price == 200
    assert db.query(LedgerEntry).one().amount == -400
    assert db.query(V3Notification).count() == db.query(V3OutboxEvent).count() == 1
    set_rates(db, (1, "200", "225.50"), (2, "60", "75"))
    assert db.query(AuditLog).filter_by(action="feed_selling_rate_changed").count() == 2
    with pytest.raises(HTTPException) as conflict:
        set_rates(db, (1, "225.50", "230"), (2, "60", "80"))
    assert conflict.value.status_code == 409
    assert db.get(FeedProduct, 1).selling_price == D("225.50")
    with pytest.raises(HTTPException):
        set_rates(db, (1, "225.50", "230"), did=2)
    with pytest.raises(ValidationError):
        FeedSellingRatesIn(rates=[dict(product_id=1, expected_price=225, selling_price=0)])


def test_purchase_without_rate_preserves_catalog_payment_and_later_rate(fx513):
    db = fx513
    dealer, _, _ = fixtures(db)
    body = PurchaseRegisterBatchIn(idempotency_key="v531-new-purchase", lines=[
        dict(dealer_id=dealer, product_id=1, purchase_date=DAY, quantity="5", purchase_rate="120")
    ], payment=dict(paid_on=DAY, amount="300", method="CASH"))
    rec = confirm_batch(db, 1, 1, body.model_dump())["receipts"][0]
    db.commit()
    assert db.get(FeedProduct, 1).selling_price == 200
    assert db.get(FeedProduct, 1).stock_quantity == 105
    assert D(rec["total"]) == 600 and D(rec["paid"]) == 300
    set_rates(db, (1, "200", "250"))
    correction = PurchaseRegisterCorrectionsIn(idempotency_key="v531-correct-purchase",
        preserve_selling_rate=True, changes=[dict(id=rec["lines"][0]["id"], line=dict(
            product_id=1, quantity="4", purchase_rate="120"))])
    revised = correct_receipt(db, 1, 1, rec["receipt"], correction.model_dump())
    db.commit()
    assert db.get(FeedProduct, 1).selling_price == 250
    assert db.get(FeedProduct, 1).stock_quantity == 104
    assert D(revised["total"]) == 480 and D(revised["paid"]) == 300
    assert db.query(FeedDealerPayment).count() == 1
    assert correct_receipt(db, 1, 1, rec["receipt"], correction.model_dump()) == revised


def test_old_purchase_correction_never_rolls_back_independent_rate(fx513):
    db = fx513
    dealer, _, _ = fixtures(db)
    rec = confirm_batch(db, 1, 1, dict(idempotency_key="v531-legacy-purchase", lines=[line(dealer)]))["receipts"][0]
    db.commit()
    # An independent rate change away and back to the historical rate still belongs
    # to the catalog, not to the old purchase.
    set_rates(db, (1, "210", "240"))
    set_rates(db, (1, "240", "210"))
    out = correct_receipt(db, 1, 1, rec["receipt"], dict(idempotency_key="v531-delete-old",
        preserve_selling_rate=True, changes=[dict(id=rec["lines"][0]["id"], delete=True, line=None)]))
    db.commit()
    assert not out["lines"] and D(out["total"]) == 0
    assert db.get(FeedProduct, 1).stock_quantity == 100
    assert db.get(FeedProduct, 1).selling_price == 210


def test_offline_quoted_rate_conflict_does_not_post_or_reprice(fx513):
    db = fx513
    def quoted(key, rate, day):
        return FeedSaleIn(customer_id=1, sale_date=day, idempotency_key=key,
            items=[dict(product_id=1, quantity="2", expected_selling_price=rate)], auto_notify=False)
    service = FeedInventoryService(db, 1, 1)
    def submit(body):
        return service.sell(body.model_dump(), payload_fingerprint(body.model_dump(mode="json")), False)
    original = quoted("v531-quoted-original", "200", DAY)
    sale, created = submit(original); db.commit()
    assert created and sale.total_amount == 400
    set_rates(db, (1, "200", "225"))
    replay, created = submit(original)
    assert not created and replay.total_amount == 400
    db.commit()
    with pytest.raises(FeedInventoryError) as conflict:
        submit(quoted("v531-offline-conflict", "200", DAY+timedelta(days=1)))
    assert conflict.value.status_code == 409
    db.rollback()
    assert db.query(FeedSale).count() == db.query(LedgerEntry).count() == 1
    assert db.get(FeedProduct, 1).stock_quantity == 98
    assert db.query(V3Notification).count() == 0
    new, _ = submit(quoted("v531-new-price-sale", "225", DAY+timedelta(days=1))); db.commit()
    assert new.total_amount == 450
    assert db.query(V3Notification).count() == 0
    assert db.get(FeedProduct, 1).stock_quantity == 96
