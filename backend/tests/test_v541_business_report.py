"""Reporting is read-only and independent of payment timing and feed payment splits."""
from datetime import date, datetime, timezone
from decimal import Decimal as D
from test_v381_billing_v3_reconciliation import fx, v3, START, END
from app.models import FeedProduct, FeedSale, FeedSaleItem, MilkDispatch, OperatingExpense, V3MilkValuation
from app.services.business_report import operating_report


def sale(db,ctx,farmer,product,day,key,void=False):
    row=FeedSale(dairy_id=ctx.dairy.id,customer_id=farmer.id,sale_date=day,
        total_amount=D('1680'),received_amount=D('500'),payment_mode='BILL',
        idempotency_key=key,payload_hash='test',created_by=ctx.user.id,
        voided_at=datetime.now(timezone.utc) if void else None)
    db.add(row);db.flush()
    db.add(FeedSaleItem(dairy_id=ctx.dairy.id,sale_id=row.id,product_id=product.id,
        quantity=1,selling_price=1680,purchase_cost=1500,line_total=1680))


def test_independent_margins_and_date_filter(fx):
    db,ctx,farmer=fx
    product=FeedProduct(dairy_id=ctx.dairy.id,product_name='Feed',product_code='F',
        unit='BAG',purchase_price=2000,selling_price=2200)
    db.add(product);db.flush()
    sale(db,ctx,farmer,product,START,'live')
    sale(db,ctx,farmer,product,START,'void',void=True)
    sale(db,ctx,farmer,product,date(2026,12,1),'outside')
    row=v3(db,ctx,farmer); val=db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
    val.amount=D('420')
    dispatch=MilkDispatch(dairy_id=ctx.dairy.id,dispatch_date=START,litres=10,amount=500,
        approval_status='PENDING')
    db.add(dispatch);db.flush()
    r=operating_report(db,ctx.dairy.id,START,END)
    assert r['milk_status']=='REVIEW_PENDING' and r['milk_margin'] is None and r['report_net'] is None
    assert r['pending_sales_count']==1 and r['milk_active_days']==1
    assert D(r['feed_revenue'])==1680 and D(r['feed_cost'])==1500 and D(r['feed_margin'])==180
    assert D(r['daily'][0]['feed_margin'])==180
    dispatch.approval_status='APPROVED';db.flush()
    r=operating_report(db,ctx.dairy.id,START,END)
    assert r['milk_status']=='READY' and D(r['milk_margin'])==80
    assert D(r['milk_sale_litres'])==10 and r['milk_approved_days']==1
    assert D(r['milk_profit_after_adjustments'])==80
    # No extra money/profit is generated from part-cash collection.
    assert D(r['feed_margin'])==180
    # A feed-only date is independent of any unfinished milk on other dates.
    r=operating_report(db,ctx.dairy.id,date(2026,12,1),date(2026,12,1))
    assert r['milk_status']=='NO_ACTIVITY' and r['milk_margin'] is None
    assert D(r['report_net'])==180
