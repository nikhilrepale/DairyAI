"""Date-bounded purchase history and tenant/centre scoped sales summaries."""
from datetime import timedelta, datetime, timezone
from decimal import Decimal

from app.models import FeedSale, StockPurchase
from app.routes import register_tools as reg
from app.routes.feed_inventory import create_feed_sale
from app.services.feed_inventory import FeedInventoryService
from test_v487_feed_register import FeedRegisterFixture


class TestV509FeedWorkspaces(FeedRegisterFixture):
    def test_summary_pagination_and_centre_scope(self):
        create_feed_sale(self.body("v509-a-0001"), self.owner, self.db)
        create_feed_sale(self.body("v509-b-0001", farmer=2), self.owner, self.db)
        deleted = create_feed_sale(self.body("v509-a-void",farmer=3), self.owner, self.db)
        self.db.get(FeedSale, deleted["sale"]["id"]).voided_at = datetime.now(timezone.utc)
        self.db.commit()
        def summary(ctx, **params):
            return reg.feed_register_summary(ctx, self.day, self.day,
                db=self.db, **{"q": "", "offset": 0, "limit": 100, **params})
        day = summary(self.owner)
        assert day["count"] == 2 and Decimal(day["total"]) == 800
        page = summary(self.owner, group="farmer", limit=1)
        assert page["next_offset"] == 1
        assert page["rows"][0]["farmer_id"] == 1
        assert summary(self.owner, group="farmer", offset=1)["rows"][0]["farmer_id"] == 2
        assert summary(self.owner, group="farmer", q="2")["rows"][0]["farmer_id"] == 2
        assert summary(self.collector, group="farmer")["rows"][0]["farmer_id"] == 1
        assert Decimal(summary(self.collector)["total"]) == 400

    def test_purchase_date_and_product_filters(self):
        for i, day in enumerate((self.day, self.day, self.day-timedelta(days=1))):
            self.db.add(StockPurchase(dairy_id=1, product_id=1,
                quantity=2, purchase_rate=100, supplier="Sample", purchase_date=day,
                idempotency_key=f"v509-purchase-{i}", payload_hash=str(i), created_by=1))
        self.db.commit()
        service = FeedInventoryService(self.db, 1, 1)
        today = service.purchase_history(limit=10,start_date=self.day,end_date=self.day)
        assert len(today) == 2
        assert service.purchase_history(limit=1,start_date=self.day,end_date=self.day,offset=1)[0]["id"] == today[1]["id"]
        assert len(service.purchase_history()) == 3
        assert service.purchase_history(product_id=999) == []
