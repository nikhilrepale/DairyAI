"""Service-only history checks do not need a running API or authentication."""
from datetime import timedelta, datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import Base, Dairy, FeedProduct, StockPurchase, FeedSale, FeedSaleItem, Customer
from app.services.feed_inventory import FeedInventoryService
from app.services.feed_preferences import recent_product_counts
from app.services.platform_remittance import india_today


def test_purchase_history_and_ranking_are_date_bounded_and_tenant_scoped():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    today = india_today()
    try:
        with Session(engine) as db:
            for i in (1, 2):
                db.add(Dairy(id=i, name=f"Dairy {i}", dairy_code=f"D{i}"))
                db.add(Customer(id=i, dairy_id=i, code="1", name="Farmer"))
                db.add(FeedProduct(id=i, dairy_id=i, product_code="F", product_name="Feed", unit="BAG",
                    stock_quantity=100, purchase_price=100, selling_price=200, average_cost=100))
            for i, day in enumerate((today, today, today-timedelta(days=1), today), 1):
                tenant = 2 if i == 4 else 1
                db.add(StockPurchase(dairy_id=tenant, product_id=tenant, quantity=2,
                    purchase_rate=100, supplier="Test", purchase_date=day,
                    idempotency_key=f"purchase-{i}", payload_hash=str(i), created_by=1))
            for i, day in enumerate((today, today-timedelta(days=29), today-timedelta(days=30), today, today), 1):
                tenant = 2 if i == 5 else 1
                db.add(FeedSale(id=i, dairy_id=tenant, customer_id=tenant, sale_date=day, total_amount=200,
                    idempotency_key=f"receipt-{i}", payload_hash=str(i), created_by=1,
                    voided_at=datetime.now(timezone.utc) if i == 4 else None))
                db.add(FeedSaleItem(dairy_id=tenant, sale_id=i, product_id=tenant, quantity=1,
                    selling_price=200, line_total=200, purchase_cost=100))
            db.commit()
            service = FeedInventoryService(db, 1, 1)
            purchases = service.purchase_history(start_date=today, end_date=today)
            assert len(purchases) == 2 and all(x["product_id"] == 1 for x in purchases)
            assert service.purchase_history(limit=1, start_date=today, end_date=today, offset=1) == purchases[1:]
            assert len(service.purchase_history()) == 3
            assert service.purchase_history(product_id=2) == []
            assert recent_product_counts(db,1) == {1:2}
            assert recent_product_counts(db,2) == {2:1}
    finally:
        engine.dispose()
