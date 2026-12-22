"""Source-aligned V3.29 term ledger: tenant scope, notices, valuations, inventory, finance."""
from datetime import date
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine, func
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    AuditLog, BillingPeriod, Customer, Dairy, DairyMembership,
    DairyBroadcast, DairyBroadcastRecipient, FeedProduct, FeedSale, FeedSaleItem,
    LedgerEntry, MilkRateChart, StockMovement, User, V3MilkCollection,
    V3MilkQualityTest, V3MilkValuation, V3Notification, V3OutboxEvent,
)
from app.routes.term_ledger import (
    MilkCorrection, FeedCorrection, correct_milk, correct_feed, milk_ledger, feed_ledger,
)
from app.security import TenantContext
from app.services.ledger import LedgerService
from app.services.settlements import SettlementService

DAY = date(2026, 11, 19)


@pytest.fixture()
def dairy_data():
    engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        d=Dairy(name='Corrections Test Dairy',dairy_code='CORR01')
        db.add(d);db.flush()
        user=User(name='Owner',email='owner-term@example.invalid',password_hash='x')
        db.add(user);db.flush()
        member=DairyMembership(dairy_id=d.id,user_id=user.id,role='OWNER')
        db.add(member)
        farmer=Customer(dairy_id=d.id,name='Farmer Kiran',code='104',active=True)
        db.add(farmer);db.flush()
        chart=MilkRateChart(dairy_id=d.id,version=1,name='Fixed',milk_type='cow',
                            chart_type='FIXED_RATE',status='ACTIVE',effective_from=DAY,
                            fixed_rate=Decimal('40'),created_by=user.id)
        db.add(chart);db.flush()
        row=V3MilkCollection(dairy_id=d.id,farmer_id=farmer.id,collector_id=user.id,
                             collection_date=DAY,shift='morning',milk_type='cow',
                             quantity_litres=Decimal('10.000'),client_request_id=str(uuid4()),
                             state='PRICED',delivery_state='SENT',version=2)
        db.add(row);db.flush()
        quality=V3MilkQualityTest(dairy_id=d.id,collection_id=row.id,fat=Decimal('4.000'),
                                  snf=Decimal('8.500'),tested_by=user.id)
        db.add(quality);db.flush()
        valuation=V3MilkValuation(dairy_id=d.id,collection_id=row.id,
                                  quality_test_id=quality.id,rate_chart_id=chart.id,
                                  rate_per_litre=Decimal('40'),amount=Decimal('400'))
        db.add(valuation)
        product=FeedProduct(dairy_id=d.id,product_name='Cattle Feed',product_code='FEED01',
                            unit='BAG',purchase_price=Decimal('100'),selling_price=Decimal('200'),
                            stock_quantity=Decimal('6.000'),average_cost=Decimal('100'))
        db.add(product);db.flush()
        sale=FeedSale(dairy_id=d.id,customer_id=farmer.id,sale_date=DAY,
                      total_amount=Decimal('400'),idempotency_key=str(uuid4()),
                      payload_hash='hash',created_by=user.id)
        db.add(sale);db.flush()
        item=FeedSaleItem(dairy_id=d.id,sale_id=sale.id,product_id=product.id,
                          quantity=Decimal('2.000'),selling_price=Decimal('200'),
                          purchase_cost=Decimal('100'),line_total=Decimal('400'))
        db.add(item)
        db.add(LedgerEntry(dairy_id=d.id,customer_id=farmer.id,entry_type='feed_debit',
                           amount=Decimal('-400'),entry_date=DAY,
                           reference=f'feed-sale-{sale.id}',description=f'Feed sale #{sale.id}'))
        db.commit()
        ctx=TenantContext(user=user,dairy=d,membership=member)
        yield db,ctx,farmer,row,sale,item,product
    engine.dispose()


def test_sent_milk_correction_revalues_and_notifies_atomically(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    query=milk_ledger(ctx,DAY,DAY,q='104',limit=80,offset=0,db=db)
    assert len(query['rows'])==1
    assert query['rows'][0]['amount']=='400.00'
    first=correct_milk(row.id,MilkCorrection(expected_version=row.version,litres='12.000',
        fat='4.000',snf='8.500',reason='Corrected analyzer slip'),ctx,db)
    assert first['changed'] and first['farmer_notified']
    assert first['row']['state']=='SENT'
    assert first['row']['amount']=='480.00'
    assert db.query(V3Notification).filter_by(farmer_id=farmer.id).count()==1
    assert db.query(V3OutboxEvent).count()==1
    assert db.query(AuditLog).filter_by(action='term_milk_corrected').count()==1
    with pytest.raises(HTTPException) as old_version:
        correct_milk(row.id,MilkCorrection(expected_version=2,litres='14',fat='4',snf='8.5',reason='Old browser'),ctx,db)
    assert old_version.value.status_code==409
    assert db.query(V3Notification).count()==1


def test_unpriced_milk_is_approved_on_complete_owner_correction(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    row.state='RECEIVED';row.delivery_state='CHECK'
    db.query(V3MilkValuation).filter_by(collection_id=row.id).delete()
    db.query(V3MilkQualityTest).filter_by(collection_id=row.id).delete()
    db.commit()
    result=correct_milk(row.id,MilkCorrection(expected_version=row.version,litres='11',
        fat='4.5',snf='8.6',reason='Measure updated'),ctx,db)
    assert result['row']['state']=='SENT'
    assert result['row']['quality_approved']
    assert db.query(V3MilkQualityTest).count()==1
    assert db.query(V3Notification).count()==1
    assert db.query(V3MilkQualityTest).one().fat==Decimal('4.5')


def test_feed_correction_posts_delta_without_double_counting(dairy_data):
    db,ctx,farmer,row,sale,item,product=dairy_data
    preview=feed_ledger(ctx,DAY,DAY,q='Kiran',sort='desc',limit=80,offset=0,db=db)
    assert len(preview['rows'])==1
    result=correct_feed(sale.id,item.id,FeedCorrection(expected_quantity='2',expected_price='200',
        expected_sale_total='400',quantity='3',price='210',reason='Additional bag issued'),ctx,db)
    assert result['changed'] and result['farmer_notified']
    assert result['row']['line_total']=='630.00'
    assert product.stock_quantity==Decimal('5.000')
    assert db.query(StockMovement).filter_by(reason='sale_correction').count()==1
    assert LedgerService(db,ctx.dairy.id).balance(farmer.id)==Decimal('-630.00')
    bill=SettlementService(db,ctx.dairy.id).customer_preview(farmer,DAY,DAY)
    assert bill['feed_purchase_amount']=='630.00'
    assert bill['feed_amount']=='400.00'
    assert db.query(V3Notification).filter_by(dairy_id=ctx.dairy.id,feed_sale_id=sale.id,farmer_id=farmer.id).count()==1
    assert db.query(V3OutboxEvent).count()==1
    with pytest.raises(HTTPException) as duplicate:
        correct_feed(sale.id,item.id,FeedCorrection(expected_quantity='2',expected_price='200',
        expected_sale_total='400',quantity='4',price='200',reason='Stale edit'),ctx,db)
    assert duplicate.value.status_code==409
    result2=correct_feed(sale.id,item.id,FeedCorrection(expected_quantity='3',expected_price='210',
        expected_sale_total='630',quantity='1',price='210',reason='Two bags returned'),ctx,db)
    assert result2['row']['line_total']=='210.00'
    assert product.stock_quantity==Decimal('7.000')
    assert LedgerService(db,ctx.dairy.id).balance(farmer.id)==Decimal('-210.00')
    assert SettlementService(db,ctx.dairy.id).customer_preview(farmer,DAY,DAY)['feed_amount']=='210.00'


def test_finalized_term_blocks_milk_and_feed_edits(dairy_data):
    db,ctx,farmer,row,sale,item,product=dairy_data
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=date(2026,11,11),
                         end_date=date(2026,11,20),status='FINALIZED'))
    db.commit()
    assert not milk_ledger(ctx,DAY,DAY,limit=80,q='',offset=0,db=db)['rows'][0]['editable']
    assert not feed_ledger(ctx,DAY,DAY,limit=80,q='',sort='asc',offset=0,db=db)['rows'][0]['editable']
    with pytest.raises(HTTPException) as milk_lock:
        correct_milk(row.id,MilkCorrection(expected_version=row.version,litres='12',
            fat='4',snf='8.5',reason='Trying finalized edit'),ctx,db)
    assert milk_lock.value.status_code==409
    with pytest.raises(HTTPException) as feed_lock:
        correct_feed(sale.id,item.id,FeedCorrection(expected_quantity='2',expected_price='200',
            expected_sale_total='400',quantity='3',price='200',reason='Trying finalized edit'),ctx,db)
    assert feed_lock.value.status_code==409
    assert db.query(V3Notification).count()==0
    assert db.query(V3Notification).filter_by(feed_sale_id=sale.id).count()==0


def test_out_of_stock_cannot_mutate_ledger_or_inventory(dairy_data):
    db,ctx,farmer,row,sale,item,product=dairy_data
    with pytest.raises(HTTPException) as err:
        correct_feed(sale.id,item.id,FeedCorrection(expected_quantity='2',expected_price='200',
            expected_sale_total='400',quantity='10',price='200',reason='Incorrect count'),ctx,db)
    assert err.value.status_code==409
    assert product.stock_quantity==Decimal('6.000')
    assert db.query(LedgerEntry).count()==1
    assert db.query(StockMovement).count()==0


def test_http_routes_authorization_and_saving(dairy_data, monkeypatch):
    from fastapi.testclient import TestClient
    from app.database import get_db
    from app.main import app
    from app.security import create_access_token
    db,ctx,farmer,row,sale,item,product=dairy_data
    monkeypatch.setenv('JWT_SECRET_KEY','test-term-corrections-'+'s'*40)
    def db_dep():
        yield db
    app.dependency_overrides[get_db]=db_dep
    try:
        with TestClient(app) as c:
            assert c.get('/api/v3/owner/term-ledger/milk',params={'start':str(DAY),'end':str(DAY)}).status_code==401
            headers={'Authorization':f'Bearer {create_access_token(ctx.user.id,ctx.dairy.id)}'}
            list_result=c.get('/api/v3/owner/term-ledger/milk',params={
                'start':str(DAY),'end':str(DAY),'q':'Kiran'},headers=headers)
            assert list_result.status_code==200,list_result.text
            assert len(list_result.json()['rows'])==1
            amended=c.put(f'/api/v3/owner/term-ledger/milk/{row.id}',headers=headers,json={
                'expected_version':row.version,'litres':'12.000','fat':'4.000',
                'snf':'8.500','reason':'Correction at counter'})
            assert amended.status_code==200,amended.text
            assert amended.json()['farmer_notified']
            feeds=c.get('/api/v3/owner/term-ledger/feed',params={
                'start':str(DAY),'end':str(DAY),'q':'104'},headers=headers)
            assert feeds.status_code==200,feeds.text
            assert len(feeds.json()['rows'])==1
    finally:
        app.dependency_overrides.clear()


def test_v441_pending_estimate_is_read_only(dairy_data):
    db,ctx,farmer,row,*_=dairy_data
    row.state='RECEIVED';row.delivery_state='CHECK'
    row.collector_fat=Decimal('3.5');row.collector_snf=Decimal('8.5')
    db.query(V3MilkValuation).filter_by(collection_id=row.id).delete()
    db.query(V3MilkQualityTest).filter_by(collection_id=row.id).delete()
    db.commit()
    result=milk_ledger(ctx,DAY,DAY,q='104',limit=80,offset=0,db=db)['rows'][0]
    assert result['price_is_estimate'] is True
    assert Decimal(result['rate'])==Decimal('40')
    assert Decimal(result['amount'])==Decimal('400')
    assert db.query(V3MilkQualityTest).count()==0
    assert db.query(V3MilkValuation).count()==0
    assert db.query(V3Notification).count()==0
    assert row.delivery_state=='CHECK'


def test_v446_notice_correction_preserves_each_sent_revision_and_scope(dairy_data):
    from app.models import V3FarmerLogin
    from app.routes.ecosystem import notifications, notification_entry
    from app.routes.owner_workflow import send_ready, SendIn
    db, ctx, farmer, row, *_ = dairy_data

    def farmer_context(customer):
        user = User(name=customer.name, email=f"farmer-{customer.id}@example.invalid", password_hash="x")
        db.add(user); db.flush()
        membership = DairyMembership(dairy_id=ctx.dairy.id, user_id=user.id, role="FARMER")
        db.add_all([membership, V3FarmerLogin(dairy_id=ctx.dairy.id, user_id=user.id, farmer_id=customer.id)])
        db.commit()
        return TenantContext(user=user, dairy=ctx.dairy, membership=membership)

    reader = farmer_context(farmer)
    def edit(litres, review=False):
        return correct_milk(row.id, MilkCorrection(expected_version=row.version,
            litres=str(litres), fat="4", snf="8.5", reason="Corrected measurement", review=review), ctx, db)

    edit(9)
    first_note = db.query(V3Notification).filter_by(farmer_id=farmer.id).one()
    first_id = first_note.id
    edit(11, True)
    edit(12, True)
    assert db.query(V3Notification).count() == 3
    assert send_ready(SendIn(collection_date=DAY, shift="morning"), ctx, db)["sent"] == 0
    inbox = notifications(reader, limit=40, db=db)["notifications"]
    assert len(inbox) == 3
    corrections = {note["kind"]:note["correction"] for note in inbox}
    first = corrections["MILK_CORRECTED_V3"]
    latest = corrections["MILK_CORRECTED_V5"]
    assert Decimal(first["before"]["amount"]) == 400
    assert Decimal(first["after"]["amount"]) == 360
    assert Decimal(first["before"]["rate"]) == 40
    assert Decimal(latest["before"]["amount"]) == 440
    assert Decimal(latest["after"]["amount"]) == 480
    assert notification_entry(first_id, reader, db)["correction"] == first
    assert db.query(V3Notification).count() == 3

    stranger = Customer(dairy_id=ctx.dairy.id, code="999", name="Other farmer", active=True)
    db.add(stranger); db.commit()
    unrelated = farmer_context(stranger)
    assert notifications(unrelated, limit=40, db=db)["notifications"] == []
    with pytest.raises(HTTPException) as ex:
        notification_entry(first_id, unrelated, db)
    assert ex.value.status_code == 404
