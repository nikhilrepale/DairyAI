"""Regression: owner-approved V3 milk must enter frozen farmer bills exactly once."""
import os
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')

from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models import (
    Dairy, User, Customer, ScanBatch, ScanRow, V3MilkCollection,
    V3MilkQualityTest, V3MilkValuation, CustomerBill, BillingPeriod, MilkRateChart,
    DairyFinancialPolicy, AnamatEntry, LedgerEntry, V3FarmerLogin, V3Notification, V3OutboxEvent,
)
from app.services.settlements import SettlementService
from app.routes.experience import (
    bill_preview, finalize_billing, DateRange,
    download_finalized_bills_pdf, download_settlement_excel,
)
from app.services.pdf_statements import build_farmer_bills_pdf
from app.routes.ecosystem import farmer_dashboard, notification_entry
from app.services.amount_words import marathi_rupees

START, END = date(2026, 11, 21), date(2026, 11, 30)

@pytest.fixture()
def fx():
    engine=create_engine('sqlite://', connect_args={'check_same_thread':False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy=Dairy(name='चाचणी डेअरी',dairy_code='BILL381')
        owner=User(name='Owner',email='billing381@test.invalid',password_hash='x')
        db.add_all([dairy,owner]);db.flush()
        farmer=Customer(dairy_id=dairy.id,code='3',name='सारिका पाटील',payout_method='CASH')
        db.add(farmer);db.flush()
        db.add(MilkRateChart(dairy_id=dairy.id,version=1,name='Test rate',milk_type='cow',
            chart_type='FIXED_RATE',effective_from=date(2026,1,1),created_by=owner.id))
        db.flush()
        ctx=SimpleNamespace(dairy=dairy,user=owner)
        yield db, ctx, farmer
    engine.dispose()

def v3(db,ctx,farmer,day=START,shift='morning',state='PRICED',delivery='SENT',litres='10.000'):
    row=V3MilkCollection(dairy_id=ctx.dairy.id,farmer_id=farmer.id,collector_id=ctx.user.id,
        collection_date=day,shift=shift,milk_type='cow',quantity_litres=Decimal(litres),
        client_request_id=f'{day.isoformat()}-{shift}-{farmer.id}',
        state=state,delivery_state=delivery)
    db.add(row);db.flush()
    if state=='PRICED':
        quality=V3MilkQualityTest(dairy_id=ctx.dairy.id,collection_id=row.id,
            fat=Decimal('3.5'),snf=Decimal('8.5'),tested_by=ctx.user.id)
        db.add(quality);db.flush()
        db.add(V3MilkValuation(dairy_id=ctx.dairy.id,collection_id=row.id,
            quality_test_id=quality.id,rate_chart_id=1,
            rate_per_litre=Decimal('41'),amount=Decimal(litres)*Decimal('41')))
        db.flush()
    return row


def test_v3_sent_milk_appears_in_bill_pdf_and_excel(fx):
    db, ctx, farmer=fx
    v3(db,ctx,farmer,shift='morning',litres='10')
    v3(db,ctx,farmer,shift='evening',litres='8')
    db.commit()
    preview=bill_preview(ctx,START,END,db)
    assert preview['v3_included_count']==2
    assert preview['unreconciled_v3_count']==0
    bill=next(b for b in preview['bills'] if b['customer_id']==farmer.id)
    assert Decimal(bill['milk_amount'])==Decimal('738.00')
    assert Decimal(bill['litres'])==Decimal('18.000')
    assert {x['source'] for x in bill['milk_lines']}=={'V3'}
    assert len(bill['milk_lines'])==2
    assert Decimal(preview['totals']['milk_amount'])==Decimal('738.00')
    final=finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert final['already_finalized'] is False
    billrow=db.query(CustomerBill).filter_by(dairy_id=ctx.dairy.id,customer_id=farmer.id).one()
    assert billrow.snapshot['milk_amount']=='738.00'
    assert billrow.snapshot['has_activity'] is True
    pdf=download_finalized_bills_pdf(final['period_id'],ctx,None,db)
    xlsx=download_settlement_excel(final['period_id'],ctx,db)
    assert pdf.body.startswith(b'%PDF-')
    assert xlsx.body[:2]==b'PK'
    with ZipFile(BytesIO(xlsx.body)) as archive:
        assert b'738' in archive.read('xl/worksheets/sheet1.xml')
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']


def test_unapproved_and_unsent_are_not_payable_and_block_finalization(fx):
    db,ctx,farmer=fx
    first=v3(db,ctx,farmer,state='RECEIVED',delivery='CHECK')
    db.commit()
    preview=bill_preview(ctx,START,END,db)
    assert preview['v3_included_count']==0
    assert preview['v3_issue_counts']['NEEDS_APPROVAL']==1
    assert preview['bills'][0]['milk_amount']=='0.00'
    with pytest.raises(HTTPException) as error:
        finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert error.value.status_code==409
    db.delete(first);db.flush()
    v3(db,ctx,farmer,state='PRICED',delivery='READY')
    db.commit()
    preview=bill_preview(ctx,START,END,db)
    assert preview['v3_issue_counts']['NEEDS_SENDING']==1
    assert preview['totals']['milk_amount']=='0.00'


def test_dual_source_duplicate_is_not_paid_twice(fx):
    db,ctx,farmer=fx
    v3(db,ctx,farmer)
    scan=ScanBatch(dairy_id=ctx.dairy.id,kind='milk',status='approved')
    db.add(scan);db.flush()
    db.add(ScanRow(dairy_id=ctx.dairy.id,batch_id=scan.id,customer_id=farmer.id,
        collection_date=START,session='morning',milk_type='cow',quantity=10,
        fat=3.5,snf=8.5,approved=True,calculated_amount=Decimal('410'),rate_per_litre=Decimal('41')))
    db.commit()
    preview=bill_preview(ctx,START,END,db)
    assert preview['v3_issue_counts']['DUPLICATE_V2_V3']==1
    assert preview['v3_included_count']==0
    assert Decimal(preview['totals']['milk_amount'])==Decimal('410.00')
    with pytest.raises(HTTPException) as error:
        finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert error.value.status_code==409


def test_wrong_dairy_is_isolated(fx):
    db,ctx,farmer=fx
    v3(db,ctx,farmer)
    other=Dairy(name='Other',dairy_code='BILL381_OTHER')
    db.add(other);db.flush()
    assert SettlementService(db,other.id).term_preview(START,END)['totals']['milk_amount']=='0.00'


def test_legacy_priced_check_rows_can_be_sent_from_ready_tab(fx):
    from app.routes.owner_workflow import workflow_register, send_ready, SendIn
    db, ctx, farmer = fx
    row=v3(db, ctx, farmer, state='PRICED', delivery='CHECK')
    db.commit()
    listing=workflow_register(ctx, stage='READY', collection_date=START,
        shift='morning', center_id=None, q='', cursor=None, limit=80, db=db)
    assert [x['id'] for x in listing['rows']]==[row.id]
    sent=send_ready(SendIn(collection_date=START, shift='morning'), ctx, db)
    assert sent['sent']==1
    assert bill_preview(ctx, START, END, db)['v3_included_count']==1


def test_anamat_is_a_deduction_and_final_bill_notice_opens_the_frozen_bill(fx):
    db, ctx, farmer = fx
    db.add(DairyFinancialPolicy(dairy_id=ctx.dairy.id, version=1, effective_from=START,
        anamat_enabled=True, anamat_rate=Decimal('1'), management_deduction=Decimal('5'),
        created_by=ctx.user.id))
    v3(db, ctx, farmer, litres='10')
    db.commit()

    preview = SettlementService(db, ctx.dairy.id).term_preview(START, END)
    bill = next(item for item in preview['bills'] if item['customer_id'] == farmer.id)
    assert bill['milk_amount'] == '410.00'
    assert bill['anamat_amount'] == '10.00'
    assert bill['management_deduction'] == '5.00'
    assert bill['total_earnings'] == '410.00'
    assert bill['total_deductions'] == '15.00'
    assert bill['payable'] == '395.00'
    assert bill['payable_in_words'] == 'तीनशे पंच्याण्णव रुपये'
    assert marathi_rupees('3818.00') == 'तीन हजार आठशे अठरा रुपये'

    result = finalize_billing(DateRange(start=START, end=END), ctx, db)
    saved = db.query(CustomerBill).filter_by(period_id=result['period_id'], customer_id=farmer.id).one()
    assert saved.snapshot['payable_in_words'] == 'तीनशे पंच्याण्णव रुपये'
    assert db.query(AnamatEntry).filter_by(customer_id=farmer.id).one().amount == Decimal('10.00')
    assert db.query(LedgerEntry).filter_by(reference=f'bill-{saved.id}-anamat').one().amount == Decimal('-10.00')
    assert db.query(LedgerEntry).filter_by(reference=f'bill-{saved.id}-management-deduction').one().amount == Decimal('-5.00')

    farmer_user = User(name='Farmer Login', email='farmer-bill-notice@test.invalid', password_hash='x')
    db.add(farmer_user); db.flush()
    db.add(V3FarmerLogin(dairy_id=ctx.dairy.id, user_id=farmer_user.id, farmer_id=farmer.id))
    db.commit()
    farmer_ctx = SimpleNamespace(dairy=ctx.dairy, user=farmer_user,
                                 membership=SimpleNamespace(role='FARMER'))
    dashboard = farmer_dashboard(farmer_ctx, date(2026, 12, 1), date(2026, 12, 10), db)
    assert dashboard['previous_finalized_bill']['snapshot']['payable_in_words'] == 'तीनशे पंच्याण्णव रुपये'
    notice = db.query(V3Notification).filter_by(kind='BILL_FINALIZED', farmer_id=farmer.id).one()
    assert db.query(V3OutboxEvent).filter_by(notification_id=notice.id).count() == 1
    assert notice.billing_period_id == result['period_id']
    opened = notification_entry(notice.id, farmer_ctx, db)
    assert opened['bill']['snapshot']['final_payable'] == '395.00'
    assert opened['bill']['start'] == START.isoformat()
