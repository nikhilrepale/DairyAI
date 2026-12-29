from datetime import timedelta
from decimal import Decimal
from app.models import FeedProduct, FeedSale
from app.routes.feed_inventory import create_feed_sale, list_products
from app.routes.centers import collector_feed_products
from app.services.feed_preferences import recent_product_counts
from app.schemas import FeedSaleIn
from test_v487_feed_register import FeedRegisterFixture


class TestV500FeedPreferences(FeedRegisterFixture):
    def test_rank_excludes_voided_old_and_other_dairy(self):
        db = self.db
        db.add(FeedProduct(id=2, dairy_id=1, product_code='B', product_name='Second',
            unit='BAG', selling_price=Decimal('100'), stock_quantity=Decimal('20'),
            purchase_price=Decimal('50'), average_cost=Decimal('50')))
        db.commit()
        def sell(key, pid, day=None):
            return create_feed_sale(FeedSaleIn(customer_id=1,sale_date=day or self.day,
                idempotency_key=key, items=[dict(product_id=pid,quantity='1')]), self.owner, db)
        sell('v500-rank-1',1)
        sell('v500-rank-2',2)
        sell('v500-rank-3',2,self.day-timedelta(days=1))
        old=sell('v500-rank-old',1,self.day-timedelta(days=100))
        deleted=sell('v500-rank-void',1,self.day-timedelta(days=2))
        from datetime import datetime, timezone
        db.get(FeedSale, deleted['sale']['id']).voided_at=datetime.now(timezone.utc)
        db.commit()
        assert recent_product_counts(db,1)=={1:1,2:2}
        assert recent_product_counts(db,2)=={}
        assert {p['id']:p['sales_count'] for p in list_products(self.owner,True,db)}=={1:1,2:2}
        assert [p['id'] for p in collector_feed_products(self.collector,db)['products']]==[2,1]
