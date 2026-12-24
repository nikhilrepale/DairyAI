"""Term review, warnings, finalization and archived-bill scope regression."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from test_v495_documents_and_kapat import fx, v3, START, END
from app.models import MilkDispatch, V3MilkQualityTest, FeedProduct, FeedSale, FeedSaleItem, Dairy, CustomerBill
from app.routes.experience import DateRange, finalize_billing, finalized_bill_snapshot, _assert_today_sale
from app.services.owner_milk_sales import term_milk_margin
from app.services.term_warnings import milk_warnings, sale_warnings, feed_warnings

def dispatch(db, ctx, date, litres=10, status='APPROVED', buyer='Test'):
    row=MilkDispatch(dairy_id=ctx.dairy.id,dispatch_date=date,litres=D(litres),
        amount=D(litres)*D(45),buyer=buyer,shift='morning',milk_type='cow',
        fat=D('3.5'),snf=D('8.5'),approval_status=status)
    db.add(row);db.flush();return row


def test_term_margin_requires_approval_and_frozen_snapshot(fx):
    db,ctx,f=fx
    ctx.membership=SimpleNamespace(role="OWNER")
    v3(db,ctx,f)
    sale=dispatch(db,ctx,START,status='PENDING')
    pending=term_milk_margin(db,ctx.dairy.id,START,END)
    assert pending['margin'] is None and pending['pending_sales']==1
    with pytest.raises(HTTPException) as err:
        finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert err.value.status_code==409
    sale.approval_status='APPROVED';db.flush()
    assert term_milk_margin(db,ctx.dairy.id,START,END)['margin']=='40.00'
    _assert_today_sale(sale,db=db,context=ctx)
    db.commit()
    result=finalize_billing(DateRange(start=START,end=END),ctx,db)
    pid=result['period_id']
    saved=finalized_bill_snapshot(pid,f.id,ctx,db)
    assert saved['customer_id']==f.id
    assert saved==finalized_bill_snapshot(pid,f.id,ctx,db)
    other=Dairy(name='Other dairy',dairy_code='OTHER');db.add(other);db.flush()
    with pytest.raises(HTTPException) as err:
        finalized_bill_snapshot(pid,f.id,SimpleNamespace(dairy=other),db)
    assert err.value.status_code==404
    with pytest.raises(HTTPException):
        _assert_today_sale(sale,db=db,context=ctx)
    assert db.query(CustomerBill).filter_by(period_id=pid).count()==1


def test_term_warning_historical_read_only(fx):
    db,ctx,f=fx
    ctx.membership=SimpleNamespace(role="OWNER")
    for n in (1,2,3):v3(db,ctx,f,day=START-timedelta(days=n))
    milk=v3(db,ctx,f,litres='25')
    quality=db.query(V3MilkQualityTest).filter_by(collection_id=milk.id).one()
    quality.fat=D('10.5')
    for n in (1,2,3):dispatch(db,ctx,START-timedelta(days=n))
    unusual=dispatch(db,ctx,START,litres=100)
    normal=dispatch(db,ctx,START,litres=11)
    product=FeedProduct(dairy_id=ctx.dairy.id,product_name='Feed',product_code='F1',unit='BAG')
    db.add(product);db.flush()
    for idx,qty in enumerate((1,100)):
        sale=FeedSale(dairy_id=ctx.dairy.id,customer_id=f.id,sale_date=START,
            total_amount=qty*100,idempotency_key='feed'+str(idx),payload_hash='x',created_by=ctx.user.id)
        db.add(sale);db.flush()
        item=FeedSaleItem(dairy_id=ctx.dairy.id,sale_id=sale.id,product_id=product.id,
            quantity=qty,selling_price=100,purchase_cost=80,line_total=qty*100)
        db.add(item);db.flush()
    warnings=milk_warnings(db,ctx.dairy.id,START,END)
    assert [(r['id'],set(r['fields'])) for r in warnings]==[(milk.id,{'fat','litres'})]
    assert milk.quantity_litres==25 and milk.delivery_state=='SENT'
    assert [r['id'] for r in sale_warnings(db,ctx.dairy.id,START,END)]==[unusual.id]
    assert normal.litres==11
    rows=feed_warnings(db,ctx.dairy.id,START,END)
    assert len(rows)==1 and rows[0]['id']==item.id and rows[0]['fields']==['quantity']
    assert not milk_warnings(db,999,START,END)
    assert not sale_warnings(db,999,START,END)
    assert not feed_warnings(db,999,START,END)
