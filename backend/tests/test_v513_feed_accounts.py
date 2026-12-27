from datetime import date, timedelta
from decimal import Decimal as D
from types import SimpleNamespace
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
import pytest
from app.models import (Base, Dairy, Customer, FeedProduct, FeedSale, FeedDealerPayment,
                        LedgerEntry, V3Notification, V3OutboxEvent, StockPurchase, StockMovement)
from app.services.feed_inventory import FeedInventoryService, FeedInventoryError, payload_fingerprint
from app.services.feed_accounts import create_dealer, purchase, payment, accounts, cancel_purchase
from app.services.settlements import SettlementService
from app.schemas import FeedSaleIn

DAY = date(2026, 12, 21)


@pytest.fixture
def fx513():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([Dairy(id=1,name='One',dairy_code='ONE'),Dairy(id=2,name='Two',dairy_code='TWO'),
                    Customer(id=1,dairy_id=1,code='12',name='Farmer'),
                    Customer(id=2,dairy_id=2,code='12',name='Other'),
                    FeedProduct(id=1,dairy_id=1,product_name='Feed',product_code='F1',unit='BAG',
                                stock_quantity=100,purchase_price=100,selling_price=200,average_cost=100)])
        db.commit()
        yield db
    engine.dispose()


def sell(db, key, mode='BILL', notify=True, amount=None, day=DAY):
    b = FeedSaleIn(customer_id=1,sale_date=day,idempotency_key=key,
                   items=[{'product_id':1,'quantity':'2'}],payment_mode=mode,
                   auto_notify=notify,received_amount=amount)
    return FeedInventoryService(db,1,1).sell(b.model_dump(),payload_fingerprint(b.model_dump(mode='json')),False)


def test_paid_sale_posts_stock_but_not_a_farmer_debit_and_notifies_once(fx513):
    db=fx513
    a,_=sell(db,'deduct-001')
    b,_=sell(db,'cash-00001','CASH',amount='400',day=DAY+timedelta(days=1))
    c,_=sell(db,'upi-000001','UPI',amount='400',day=DAY+timedelta(days=2))
    db.commit()
    replay, created=sell(db,'cash-00001','CASH',amount='400',day=DAY+timedelta(days=1))
    assert not created and replay.id==b.id
    assert db.query(LedgerEntry).count()==1 and db.query(LedgerEntry).one().amount==D('-400')
    assert db.get(FeedProduct,1).stock_quantity==94
    assert db.query(V3Notification).count()==3
    assert db.query(V3OutboxEvent).count()==3
    assert 'कपात ₹0' in db.query(V3Notification).filter_by(feed_sale_id=b.id).one().message
    assert 'Feed' in db.query(V3Notification).filter_by(feed_sale_id=c.id).one().message
    f=db.get(Customer,1)
    service=SettlementService(db,1)
    preview=service.customer_preview(f,DAY,DAY)
    assert D(preview['feed_purchase_amount'])==400
    summary=accounts(db,1,DAY,DAY+timedelta(days=2))
    assert D(summary['sales_total'])==1200
    assert D(summary['bill_deduction_sales'])==400
    assert D(summary['cash_received'])==400 and D(summary['upi_received'])==400
    with pytest.raises(FeedInventoryError):
        sell(db,'incorrect-cash','CASH',amount='399',day=DAY+timedelta(days=3))
    assert db.query(FeedSale).count()==3 and db.get(FeedProduct,1).stock_quantity==94


def test_legacy_request_fingerprint_is_stable_and_does_not_auto_send(fx513):
    db=fx513
    b=FeedSaleIn(customer_id=1,sale_date=DAY,idempotency_key='legacy-001',
                 items=[{'product_id':1,'quantity':'2'}])
    old=b.model_dump(mode='json',exclude={'auto_notify','payment_mode','received_amount'})
    assert payload_fingerprint(old)==payload_fingerprint(b.model_dump(mode='json'))
    sale,_=sell(db,'legacy-001',notify=False)
    assert sale.payment_mode=='BILL' and sale.notice_state=='PENDING'
    assert db.query(V3Notification).count()==0


def test_dealer_purchase_payment_replay_and_cancel_preserves_actual_payment(fx513):
    db=fx513
    d=create_dealer(db,1,'  Feed  Dealer ');other=create_dealer(db,2,'Feed Dealer')
    assert d.id!=other.id and create_dealer(db,1,'FEED DEALER').id==d.id
    values=dict(dealer_id=d.id,product_id=1,quantity=D('10'),purchase_rate=D('100'),
                selling_price=D('210'),purchase_date=DAY,paid_amount=D('300'),
                payment_method='UPI',idempotency_key='stock-001')
    row,created=purchase(db,1,1,values);assert created
    db.commit()
    again,created=purchase(db,1,1,values);assert not created and again.id==row.id
    assert db.query(StockPurchase).count()==1 and db.query(FeedDealerPayment).count()==1
    assert db.get(FeedProduct,1).stock_quantity==110
    assert D(accounts(db,1,DAY,DAY)['dealer_due'])==700
    payment(db,1,1,d.id,DAY,D('200'),'CASH','payment-001')
    payment(db,1,1,d.id,DAY,D('200'),'CASH','payment-001')
    assert db.query(FeedDealerPayment).count()==2 and D(accounts(db,1,DAY,DAY)['dealer_due'])==500
    with pytest.raises(FeedInventoryError):
        purchase(db,1,1,{**values,'dealer_id':other.id,'idempotency_key':'wrong-tenant'})
    cancel_purchase(db,1,1,row.id,'Incorrect entry')
    cancel_purchase(db,1,1,row.id,'Incorrect entry')
    out=accounts(db,1,DAY,DAY)
    assert D(out['purchase_total'])==0 and D(out['dealer_paid'])==500 and D(out['dealer_credit'])==500
    assert db.get(FeedProduct,1).stock_quantity==100
    assert db.query(StockMovement).count()==2
    assert D(accounts(db,2,DAY,DAY)['dealer_due'])==0


def test_additive_migration_preserves_existing_legacy_rows():
    from importlib import import_module
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    from sqlalchemy import text, inspect
    migration = import_module('migrations.versions.a51300000001_feed_payments_dealers')
    engine = create_engine('sqlite://')
    with engine.begin() as conn:
        for stmt in (
            'CREATE TABLE dairies (id INTEGER PRIMARY KEY)',
            'CREATE TABLE users (id INTEGER PRIMARY KEY)',
            'CREATE TABLE stock_purchases (id INTEGER PRIMARY KEY, quantity NUMERIC, supplier TEXT)',
            'CREATE TABLE feed_sales (id INTEGER PRIMARY KEY, total_amount NUMERIC, notice_state TEXT)',
            "INSERT INTO stock_purchases VALUES (5, 20, 'Existing supplier')",
            "INSERT INTO feed_sales VALUES (8, 320, 'SENT')",
        ):
            conn.execute(text(stmt))
        with Operations.context(MigrationContext.configure(conn)):
            migration.upgrade()
        assert tuple(conn.execute(text('SELECT id,total_amount,notice_state,payment_mode FROM feed_sales')).one()) == (8,320,'SENT','BILL')
        assert tuple(conn.execute(text('SELECT id,quantity,supplier,dealer_id,voided_at FROM stock_purchases')).one()) == (5,20,'Existing supplier',None,None)
        assert 'feed_dealer_payments' in inspect(conn).get_table_names()


def test_opening_balance_and_later_payment_are_separate_from_term_billing(fx513):
    db = fx513
    d = create_dealer(db,1,'Existing dealer',D('1500'),DAY)
    assert D(accounts(db,1,DAY,DAY)['dealer_due']) == 1500
    payment(db,1,1,d.id,DAY,D('500'),'BANK','opening-pay-001')
    assert D(accounts(db,1,DAY,DAY)['dealer_due']) == 1000
    assert db.query(LedgerEntry).count() == 0
    sell(db,'bill-00001')
    sell(db,'cash-00002','CASH',amount='400',day=DAY+timedelta(days=1))
    preview = SettlementService(db,1).term_preview(DAY,DAY)
    assert D(preview['bills'][0]['feed_purchase_amount']) == 400
