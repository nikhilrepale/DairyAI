from datetime import timedelta
from decimal import Decimal as D
import pytest
from fastapi import HTTPException
from test_v513_feed_accounts import fx513, DAY, sell
from test_v529_bulk_history import ctx, line
from app.models import FeedProduct, Customer, FeedSale, LedgerEntry, V3Notification
from app.schemas import FeedSaleIn
from app.services.feed_inventory import FeedInventoryService, FeedInventoryError, payload_fingerprint
from app.services.feed_accounts import accounts
from app.services.settlements import SettlementService
from app.routes.term_ledger import FeedBatchIn, revise_feed_batch, send_feed_corrections, FeedCorrectionSendIn, FeedVoidIn, void_feed_sale

def new_sale(db,key,mode,amount,day=DAY,notify=True):
    b=FeedSaleIn(customer_id=1,sale_date=day,idempotency_key=key,
        items=[{'product_id':1,'quantity':'2'}],payment_mode=mode,
        payment_amount=amount,auto_notify=notify)
    return FeedInventoryService(db,1,1).sell(b.model_dump(),payload_fingerprint(b.model_dump(mode='json')),False)

@pytest.mark.parametrize('mode,selected,paid,bill',[('CASH','150',150,250),('BILL','250',150,250),('CASH','400',400,0),('BILL','400',0,400),('BILL','0',400,0),('CASH','0',0,400),('UPI','150',150,250)])
def test_split_payment_ledger_bill_and_accounts(fx513,mode,selected,paid,bill):
    db=fx513
    sale,created=new_sale(db,'split-amount-001',mode,selected)
    db.commit()
    assert created and sale.paid_amount==D(paid) and sale.bill_amount==D(bill)
    replay,created=new_sale(db,'split-amount-001',mode,selected)
    assert not created and replay.id==sale.id
    assert db.get(FeedProduct,1).stock_quantity==98
    assert sum((r.amount for r in db.query(LedgerEntry)),D(0))==-D(bill)
    assert D(SettlementService(db,1).customer_preview(db.get(Customer,1),DAY,DAY)['feed_purchase_amount'])==D(bill)
    report=accounts(db,1,DAY,DAY)
    assert D(report['sales_total'])==400 and D(report['bill_deduction_sales'])==D(bill)
    assert D(report['cash_received'])+D(report['upi_received'])==D(paid)
    assert db.query(V3Notification).count()==1
    with pytest.raises(FeedInventoryError):
        new_sale(db,'split-overlimit',mode,'401',DAY+timedelta(days=1))
    assert db.query(FeedSale).count()==1 and db.get(FeedProduct,1).stock_quantity==98

def test_edit_split_recalculate_then_refund(fx513):
    db=fx513
    sale,_=new_sale(db,'split-edit-001','CASH','150')
    db.commit()
    change={**line(sale,3),'expected_received_amount':'150','cash_received_amount':'200'}
    result=revise_feed_batch(FeedBatchIn(request_id='split-edit-request-001',changes=[change]),ctx(),db)
    assert result['changed']==1
    db.refresh(sale)
    assert sale.paid_amount==200 and sale.bill_amount==400 and sale.total_amount==600
    assert sum((r.amount for r in db.query(LedgerEntry)),D(0))==-400
    send_feed_corrections(FeedCorrectionSendIn(event_ids=result['event_ids']),ctx(),db)
    with pytest.raises(HTTPException):
        void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=1,expected_sale_total='600',expected_received_amount='150',reason='test refund',refund_confirmed=True,refund_method='CASH',refunded_on=DAY),ctx(),db)
    db.rollback()
    void_feed_sale(sale.id,FeedVoidIn(expected_farmer_id=1,expected_sale_total='600',expected_received_amount='200',reason='test refund',refund_confirmed=True,refund_method='CASH',refunded_on=DAY),ctx(),db)
    assert db.get(FeedProduct,1).stock_quantity==100
    assert sum((r.amount for r in db.query(LedgerEntry)),D(0))==0

def test_additive_migration_preserves_legacy_rows_and_blocks_unsafe_downgrade():
    from importlib import import_module
    from sqlalchemy import create_engine, text
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    migration=import_module('migrations.versions.a53300000001_feed_split_payment')
    engine=create_engine('sqlite://')
    with engine.begin() as cx:
        cx.execute(text("CREATE TABLE feed_sales (id integer primary key, total_amount numeric(12,2), payment_mode varchar(8))"))
        cx.execute(text("INSERT INTO feed_sales VALUES (1,400,'BILL'),(2,400,'CASH')"))
        with Operations.context(MigrationContext.configure(cx)):
            migration.upgrade()
            assert cx.execute(text('SELECT id,total_amount,payment_mode,received_amount FROM feed_sales ORDER BY id')).all()==[(1,400,'BILL',None),(2,400,'CASH',None)]
            cx.execute(text("INSERT INTO feed_sales VALUES (3,400,'CASH',150)"))
            with pytest.raises(RuntimeError,match='split feed receipts'):
                migration.downgrade()
            assert cx.execute(text('SELECT received_amount FROM feed_sales WHERE id=3')).scalar()==150
    engine.dispose()
