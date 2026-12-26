"""Regression tests for the additive buyer directory and financial isolation."""
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, MilkDispatch, MilkSaleBuyer
from app.services.milk_buyers import list_buyers, save_buyer


def test_buyer_directory_is_dairy_scoped_and_does_not_create_dispatches():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Dairy(id=1, name="One", dairy_code="ONE"),
                    Dairy(id=2, name="Two", dairy_code="TWO")])
        db.flush()
        def sale(dairy, buyer, voided=None):
            return MilkDispatch(dairy_id=dairy, buyer=buyer, dispatch_date=date(2026, 12, 26),
                                litres=Decimal("20"), amount=Decimal("825"),
                                voided_at=voided)
        db.add_all([sale(1, " Historic Buyer "), sale(2, "Other Dairy"),
                    sale(1, "Voided Buyer", datetime(2026, 12, 26))])
        db.commit()
        raw = db.query(MilkDispatch)
        assert list_buyers(db, 1, raw) == ["Historic Buyer"]
        assert save_buyer(db, 1, "historic buyer", raw) == "Historic Buyer"
        assert save_buyer(db, 1, "  New Dairy Buyer  ", raw) == "New Dairy Buyer"
        assert save_buyer(db, 1, "NEW DAIRY BUYER", raw) == "New Dairy Buyer"
        assert list_buyers(db, 1, raw) == ["New Dairy Buyer", "Historic Buyer"]
        assert list_buyers(db, 2, raw) == ["Other Dairy"]
        assert save_buyer(db, 2, "New Dairy Buyer", raw) == "New Dairy Buyer"
        assert db.query(MilkSaleBuyer).count() == 3
        assert [(r.buyer, r.litres, r.amount) for r in db.scalars(select(MilkDispatch).order_by(MilkDispatch.id))] == [
            (" Historic Buyer ", Decimal("20"), Decimal("825")),
            ("Other Dairy", Decimal("20"), Decimal("825")),
            ("Voided Buyer", Decimal("20"), Decimal("825")),
        ]
        # A collector's historical names are restricted to the supplied query.
        assert "Other Dairy" not in list_buyers(db, 1, raw.filter(MilkDispatch.id == -1))
    engine.dispose()
