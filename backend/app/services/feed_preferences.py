"""Tenant-wide popular feed types, based on sale frequency, not mixed-unit volume."""
from datetime import timedelta
from sqlalchemy import func
from ..models import FeedSale, FeedSaleItem
from .platform_remittance import india_today

def recent_product_counts(db, dairy_id):
    today = india_today()
    return dict(db.query(FeedSaleItem.product_id, func.count(func.distinct(FeedSale.id))).join(
        FeedSale, FeedSale.id == FeedSaleItem.sale_id).filter(
        FeedSaleItem.dairy_id == dairy_id, FeedSale.dairy_id == dairy_id,
        FeedSale.voided_at.is_(None), FeedSale.sale_date.between(today-timedelta(days=89), today)
    ).group_by(FeedSaleItem.product_id).all())
