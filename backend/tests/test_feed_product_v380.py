"""V380: product catalog contains identity; prices are assigned at stock arrival."""
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import Dairy, FeedProduct, User
from app.schemas import FeedProductIn
from app.services.feed_inventory import FeedInventoryService


def test_new_feed_type_has_server_code_and_zero_default_prices():
    body = FeedProductIn(product_name="पशुखाद्य मिश्रण", unit="BAG")
    assert body.product_code is None
    assert body.purchase_price == Decimal("0")
    assert body.selling_price == Decimal("0")

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as db:
            dairy = Dairy(name="Test Dairy", dairy_code="DEMO")
            user = User(name="Test Owner", email="owner@test.invalid", password_hash="x")
            db.add_all((dairy, user))
            db.flush()
            service = FeedInventoryService(db, dairy.id, user.id)
            first = service.create_product(body.model_dump())
            second = service.create_product(FeedProductIn(product_name="मका", unit="KG").model_dump())
            assert first.product_code.startswith("FD-")
            assert first.product_code != second.product_code
            assert first.purchase_price == first.selling_price == Decimal("0")
            assert db.query(FeedProduct).count() == 2
    finally:
        engine.dispose()
