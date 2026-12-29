"""V3.31 feed correction: atomic stock, ledger, settlement, notice and audit."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (AuditLog, BillingPeriod, Customer, Dairy, DairyMembership,
                        V3OutboxEvent, FeedProduct, FeedSale,
                        FeedSaleItem, LedgerEntry, StockMovement, User, V3Notification,
                        V3MilkCollection, V3MilkQualityTest, V3MilkValuation, MilkRateChart)
from app.routes.term_ledger import (FeedReassignIn, FeedVoidIn, MilkCorrection,
                                    revise_feed_sale, void_feed_sale, correct_milk,
                                    feed_ledger)
from app.security import TenantContext
from app.services.ledger import LedgerService
from app.services.settlements import SettlementService
from app.services.feed_inventory import FeedInventoryService

DAY = date(2026, 11, 19)


@pytest.fixture()
def scenario():
    engine = create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy = Dairy(name='Mauli Dairy', dairy_code='DC1')
        db.add(dairy); db.flush()
        user = User(name='Owner', email='owner@demo.invalid', password_hash='x')
        db.add(user); db.flush()
        member = DairyMembership(dairy_id=dairy.id, user_id=user.id, role='OWNER')
        db.add(member)
        a = Customer(dairy_id=dairy.id, code='10', name='Farmer A', active=True)
        b = Customer(dairy_id=dairy.id, code='104', name='Farmer B', active=True)
        db.add_all([a,b]); db.flush()
        x = FeedProduct(dairy_id=dairy.id, product_code='FEED_A', product_name='Kandi',
                        unit='BAG', purchase_price=Decimal('100'), selling_price=Decimal('200'),
                        stock_quantity=Decimal('6'), average_cost=Decimal('90'))
        y = FeedProduct(dairy_id=dairy.id, product_code='FEED_B', product_name='Hira',
                        unit='BAG', purchase_price=Decimal('85'), selling_price=Decimal('150'),
                        stock_quantity=Decimal('10'), average_cost=Decimal('80'))
        db.add_all([x,y]); db.flush()
        sale=FeedSale(dairy_id=dairy.id, customer_id=a.id, sale_date=DAY,
                      total_amount=Decimal('400'), idempotency_key=str(uuid4()),
                      payload_hash='hash',created_by=user.id)
        db.add(sale);db.flush()
        item=FeedSaleItem(dairy_id=dairy.id, sale_id=sale.id, product_id=x.id,
                          quantity=Decimal('2'), selling_price=Decimal('200'),
                          purchase_cost=Decimal('90'),line_total=Decimal('400'))
        db.add(item)
        db.add(LedgerEntry(dairy_id=dairy.id,customer_id=a.id,entry_type='feed_debit',
                           amount=Decimal('-400'),entry_date=DAY,
                           reference=f'feed-sale-{sale.id}',description=f'Feed sale #{sale.id}'))
        db.commit()
        yield db, TenantContext(user=user, dairy=dairy, membership=member), a, b, sale, item, x, y
    engine.dispose()


def change(sale,item,a,b,x,y,**kwargs):
    values=dict(expected_farmer_id=sale.customer_id,expected_product_id=item.product_id,
                expected_quantity=item.quantity,expected_price=item.selling_price,
                expected_sale_total=sale.total_amount,farmer_id=b.id,product_id=y.id,
                expected_catalog_price=y.selling_price,quantity='3',reason='Wrong farmer and product')
    values.update(kwargs)
    return FeedReassignIn(**values)


def test_transfer_product_quantity_price_and_void_clears_all_balances(scenario):
    db, ctx, a,b,sale,item,x,y = scenario
    result=revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y),ctx,db)
    assert result['changed'] and result['farmer_notified']
    assert item.product_id == y.id and item.purchase_cost == y.average_cost
    assert item.selling_price == Decimal('150') and item.quantity == Decimal('3')
    assert sale.customer_id == b.id and sale.total_amount == Decimal('450')
    assert x.stock_quantity == Decimal('8') and y.stock_quantity == Decimal('7')
    assert LedgerService(db,ctx.dairy.id).balance(a.id) == Decimal('0')
    assert LedgerService(db,ctx.dairy.id).balance(b.id) == Decimal('-450')
    assert SettlementService(db,ctx.dairy.id).customer_preview(a,DAY,DAY)['feed_amount'] == '0.00'
    bill=SettlementService(db,ctx.dairy.id).customer_preview(b,DAY,DAY)
    assert bill['feed_purchase_amount'] == '450.00'
    assert bill['feed_amount'] == '0.00'  # no milk earnings to recover it from
    assert bill['recovery']['categories']['feed']['outstanding'] == '450.00'
    assert bill['payable'] == '0.00'
    notices=db.query(V3Notification).filter_by(dairy_id=ctx.dairy.id,feed_sale_id=sale.id).all()
    assert {r.farmer_id for r in notices}=={a.id,b.id}
    assert all('2026-11-19' in m.message and '₹' in m.message for m in notices)
    assert db.query(V3OutboxEvent).count()==2
    assert db.query(StockMovement).count()==2
    assert db.query(AuditLog).filter_by(action='term_feed_reassigned_or_revised').count()==1

    response=void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=b.id,
           expected_sale_total='450',reason='Receipt was entered by mistake'),ctx,db)
    assert response['voided'] and response['amount_reversed']=='450.00'
    assert sale.voided_at is not None and sale.void_reason
    assert x.stock_quantity == Decimal('8') and y.stock_quantity == Decimal('10')
    assert LedgerService(db,ctx.dairy.id).balance(a.id) == Decimal('0')
    assert LedgerService(db,ctx.dairy.id).balance(b.id) == Decimal('0')
    cleared=SettlementService(db,ctx.dairy.id).customer_preview(b,DAY,DAY)
    assert cleared['feed_amount'] == cleared['feed_purchase_amount'] == '0.00'
    assert cleared['recovery']['categories']['feed']['outstanding'] == '0.00'
    assert not feed_ledger(ctx,DAY,DAY,q='',sort='desc',limit=80,offset=0,db=db)['rows']
    assert db.query(FeedSale).count()==1  # audit/history is preserved
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==3
    assert db.query(StockMovement).count()==3
    assert FeedInventoryService(db,ctx.dairy.id,ctx.user.id).sales_report(DAY,DAY)['total_sales']=='0.00'
    history=FeedInventoryService(db,ctx.dairy.id,ctx.user.id).sales_history()
    assert history[0]['voided'] and history[0]['void_reason']
    with pytest.raises(HTTPException) as repeated:
        void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=b.id,
                       expected_sale_total='450',reason='Do it twice'),ctx,db)
    assert repeated.value.status_code==409
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==3


def test_quantity_update_uses_catalog_price_not_old_or_supplied_rate(scenario):
    db,ctx,a,b,sale,item,x,y=scenario
    x.selling_price=Decimal('225');db.commit()
    out=revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y,
        farmer_id=a.id,product_id=x.id,expected_catalog_price='225',quantity='3'),ctx,db)
    assert out['row']['line_total']=='675.00'
    assert sale.total_amount==Decimal('675')
    assert LedgerService(db,ctx.dairy.id).balance(a.id)==Decimal('-675')
    assert x.stock_quantity==Decimal('5')
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==1
    assert '₹675.00' in db.query(V3Notification).filter_by(feed_sale_id=sale.id).first().message


def test_guards_avoid_mutation_or_notifications(scenario):
    db,ctx,a,b,sale,item,x,y=scenario
    bad=change(sale,item,a,b,x,y,quantity='11')
    with pytest.raises(HTTPException) as stock:
        revise_feed_sale(sale.id,item.id,bad,ctx,db)
    assert stock.value.status_code==409
    with pytest.raises(HTTPException) as stale:
        revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y,expected_sale_total='999'),ctx,db)
    assert stale.value.status_code==409
    with pytest.raises(HTTPException) as updated:
        revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y,expected_catalog_price='160'),ctx,db)
    assert updated.value.status_code==409
    assert item.product_id==x.id and sale.customer_id==a.id and sale.total_amount==Decimal('400')
    assert db.query(LedgerEntry).count()==1 and db.query(StockMovement).count()==0
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==0


def test_finalized_bill_and_role_guards(scenario):
    db,ctx,a,b,sale,item,x,y=scenario
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=date(2026,11,11),
                         end_date=date(2026,11,20),status='FINALIZED'))
    db.commit()
    with pytest.raises(HTTPException) as blocked:
        revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y),ctx,db)
    assert blocked.value.status_code==409
    with pytest.raises(HTTPException) as blocked2:
        void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=a.id,
                     expected_sale_total='400',reason='Not in finalized term'),ctx,db)
    assert blocked2.value.status_code==409


def test_milk_quality_only_change_sends_detailed_notice(scenario):
    db,ctx,a,b,sale,item,x,y=scenario
    chart=MilkRateChart(dairy_id=ctx.dairy.id,version=1,name='Cow fixed',milk_type='cow',
                        chart_type='FIXED_RATE',status='ACTIVE',effective_from=DAY,
                        fixed_rate=Decimal('40'),created_by=ctx.user.id)
    db.add(chart);db.flush()
    milk=V3MilkCollection(dairy_id=ctx.dairy.id,farmer_id=a.id,
                collector_id=ctx.user.id,collection_date=DAY,shift='evening',
                milk_type='cow',quantity_litres=Decimal('10'),
                client_request_id=str(uuid4()),state='PRICED',delivery_state='SENT',version=1)
    db.add(milk);db.flush()
    quality=V3MilkQualityTest(dairy_id=ctx.dairy.id,collection_id=milk.id,
                             fat=Decimal('3.5'),snf=Decimal('8.5'),tested_by=ctx.user.id)
    db.add(quality);db.flush()
    db.add(V3MilkValuation(dairy_id=ctx.dairy.id,collection_id=milk.id,
                           quality_test_id=quality.id,rate_chart_id=chart.id,
                           rate_per_litre=Decimal('40'),amount=Decimal('400')))
    db.commit()
    out=correct_milk(milk.id,MilkCorrection(expected_version=1,litres='10',fat='4.0',
                   snf='8.5',reason='Analyzer reading corrected'),ctx,db)
    assert out['changed'] and out['farmer_notified']
    msg=db.query(V3Notification).filter_by(farmer_id=a.id).one().message
    assert '2026-11-19' in msg and '10.000' in msg and '₹400.00' in msg
    assert 'FAT 3.5 → 4.0' in msg


def test_multi_item_sale_reassigns_every_line_and_void_restores_all(scenario):
    db,ctx,a,b,sale,item,x,y=scenario
    # Receipt with two independently stocked products.
    extra=FeedSaleItem(dairy_id=ctx.dairy.id,sale_id=sale.id,product_id=y.id,
                       quantity=Decimal('1'),selling_price=Decimal('150'),
                       purchase_cost=Decimal('80'),line_total=Decimal('150'))
    db.add(extra)
    sale.total_amount=Decimal('550')
    db.query(LedgerEntry).filter_by(reference=f'feed-sale-{sale.id}').one().amount=Decimal('-550')
    db.commit()
    # Moving only one line must transfer the WHOLE receipt to B, leaving B with 2 lines.
    out=revise_feed_sale(sale.id,item.id,change(sale,item,a,b,x,y,
        product_id=x.id, expected_catalog_price=x.selling_price, quantity='2'),ctx,db)
    assert out['changed'] and sale.customer_id==b.id and sale.total_amount==Decimal('550')
    assert LedgerService(db,ctx.dairy.id).balance(a.id)==Decimal('0')
    assert LedgerService(db,ctx.dairy.id).balance(b.id)==Decimal('-550')
    bill=SettlementService(db,ctx.dairy.id).customer_preview(b,DAY,DAY)
    assert bill['feed_purchase_amount']=='550.00' and bill['feed_amount']=='0.00'
    assert bill['recovery']['categories']['feed']['outstanding']=='550.00'
    assert bill['payable']=='0.00'
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==2
    result=void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=b.id,
                          expected_sale_total='550',reason='Entire receipt incorrect'),ctx,db)
    assert result['voided'] and y.stock_quantity==Decimal('11')
    assert x.stock_quantity==Decimal('8')  # original sale inventory was deducted before fixture
    assert LedgerService(db,ctx.dairy.id).balance(a.id)==Decimal('0')
    assert LedgerService(db,ctx.dairy.id).balance(b.id)==Decimal('0')
    assert db.query(StockMovement).filter_by(reason='sale_void').count()==2


def test_read_only_void_history_and_edit_roles(scenario, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    from app.database import get_db
    from app.security import create_access_token
    db,ctx,a,b,sale,item,x,y=scenario
    monkeypatch.setenv('JWT_SECRET_KEY','local-test-'+('z'*40))
    app.dependency_overrides[get_db]=lambda:db
    token=create_access_token(ctx.user.id,ctx.dairy.id)
    headers={'Authorization':'Bearer '+token}
    try:
        with TestClient(app) as client:
            result=client.put(f'/api/v3/owner/term-ledger/feed/{sale.id}/items/{item.id}/revise',
                json=change(sale,item,a,b,x,y).model_dump(mode='json'), headers=headers)
            assert result.status_code==200, result.text
            assert result.json()['row']['farmer_id']==b.id
            cancelled=client.post(f'/api/v3/owner/term-ledger/feed/{sale.id}/void',
                json=FeedVoidIn(expected_farmer_id=b.id,expected_sale_total='450',
                                reason='Wrong receipt').model_dump(mode='json'),headers=headers)
            assert cancelled.status_code==200, cancelled.text
            history=client.get(f'/api/v3/owner/term-ledger/feed?start={DAY}&end={DAY}&include_voided=true',headers=headers)
            assert history.status_code==200 and history.json()['rows'][0]['voided']
            assert history.json()['rows'][0]['editable'] is False
            active=client.get(f'/api/v3/owner/term-ledger/feed?start={DAY}&end={DAY}',headers=headers)
            assert active.status_code==200 and active.json()['rows']==[]
            ctx.membership.role='MANAGER';db.commit()
            restricted=client.post(f'/api/v3/owner/term-ledger/feed/{sale.id}/void',
                json=FeedVoidIn(expected_farmer_id=b.id,expected_sale_total='450',
                                reason='Manager cannot void').model_dump(mode='json'), headers=headers)
            assert restricted.status_code==403
    finally:
        app.dependency_overrides.pop(get_db,None)
