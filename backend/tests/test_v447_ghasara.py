from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.models import FarmerLitreGhasara, LedgerEntry, CustomerBill, BillingPeriod
from app.routes.centers import (GhasaraUpdate, save_ghasara, latest_ghasara,
                                 ghasara_info, OwnerFarmerCompleteEdit, update_complete_farmer)
from app.routes.experience import finalize_billing, DateRange, bill_preview
from app.services.bill_presentation import bill_breakdown
from app.services.finance_v39 import TermAdjustments
from test_v381_billing_v3_reconciliation import fx, v3, START, END


def test_ghasara_is_opt_in_weighted_and_frozen(fx):
    db, ctx, farmer = fx
    v3(db,ctx,farmer,day=START,litres='50')
    v3(db,ctx,farmer,day=START+timedelta(days=1),litres='100')
    db.commit()
    snapshot=bill_preview(ctx,START,END,db)['bills'][0]
    assert Decimal(snapshot['ghasara_amount'])==0
    db.add(FarmerLitreGhasara(dairy_id=ctx.dairy.id,customer_id=farmer.id,
        effective_from=START+timedelta(days=1),base_litres=100,deduction_litres=1,created_by=ctx.user.id))
    db.commit()
    # Start-date delivery is untouched. A 100L delivery at 41/L loses 1L worth.
    preview=bill_preview(ctx,START,END,db)
    snap=preview['bills'][0]
    assert Decimal(snap['litres'])==150
    assert Decimal(snap['milk_amount'])==6150
    assert Decimal(snap['ghasara_litres'])==1
    assert Decimal(snap['ghasara_amount'])==41
    assert Decimal(snap['total_deductions'])==41
    assert Decimal(snap['final_payable'])==6109
    assert Decimal(preview['totals']['ghasara_amount'])==41
    assert Decimal(bill_breakdown(snap)['deduction_detail_difference'])==0
    final=finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert not final['already_finalized']
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']
    posts=db.query(LedgerEntry).filter_by(entry_type='milk_ghasara_deduction').all()
    assert len(posts)==1 and posts[0].amount==Decimal('-41')
    frozen=db.query(CustomerBill).one().snapshot
    ctx.membership=SimpleNamespace(role='OWNER')
    save_ghasara(db,ctx,farmer.id,GhasaraUpdate(enabled=False))
    db.commit()
    assert not ghasara_info(latest_ghasara(db,ctx.dairy.id,farmer.id))['enabled']
    assert db.query(CustomerBill).one().snapshot==frozen
    assert Decimal(bill_preview(ctx,START,END,db)['bills'][0]['ghasara_amount'])==41


def test_ghasara_weighted_rate_and_effective_date(fx):
    db,ctx,farmer=fx
    db.add(FarmerLitreGhasara(dairy_id=ctx.dairy.id,customer_id=farmer.id,
        effective_from=START,base_litres=100,deduction_litres=1,created_by=ctx.user.id))
    db.commit()
    rows=[{'date':str(START),'litres':'50','amount':'2000'},
          {'date':str(START),'litres':'100','amount':'5000'}]
    litres,amount,rules=TermAdjustments(db,ctx.dairy.id,START,END).ghasara(farmer.id,rows)
    assert litres==Decimal('1.500') and amount==Decimal('70.00') and len(rules)==1


def test_owner_only_settings_validation_and_finalized_boundary(fx):
    db,ctx,farmer=fx
    ctx.membership=SimpleNamespace(role='MANAGER')
    body=GhasaraUpdate(enabled=True,base_litres=100,deduction_litres=1)
    with pytest.raises(HTTPException) as exc:
        save_ghasara(db,ctx,farmer.id,body)
    assert exc.value.status_code==403
    ctx.membership.role='OWNER'
    with pytest.raises(HTTPException) as exc:
        save_ghasara(db,ctx,farmer.id,GhasaraUpdate(enabled=True,base_litres=1,deduction_litres=1))
    assert exc.value.status_code==422
    future=date.today()+timedelta(days=3)
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=date.today(),end_date=future,status='FINALIZED'))
    db.commit()
    result=update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
        name='Updated farmer',milk_category='COW1',bachat_per_litre=0,expected_version=1,ghasara=body),ctx,db)
    assert result['version']==2
    rule=latest_ghasara(db,ctx.dairy.id,farmer.id)
    assert rule.effective_from==future+timedelta(days=1)
    assert rule.deduction_litres==Decimal('1')


def test_feed_details_reconcile_legacy_items_and_total():
    bill={'feed_amount':'500','feed_lines':[{'date':'2026-12-01','amount':'300','items':[
        {'product':'Hira','quantity':'1.000','unit':'BAG','amount':'200'},
        {'product':'Kandi','quantity':'0.5','unit':'BAG','amount':'100'}]},
        {'date':'2026-12-02','amount':'150'}]}
    rows=bill_breakdown(bill)['feed_register']
    assert [r['product'] for r in rows[:2]]==['Hira','Kandi']
    assert 'quantity' not in rows[2] and rows[2]['amount']=='150'
    assert rows[3]['date'] is None and rows[3]['amount']=='50'
    assert sum(Decimal(r['amount']) for r in rows)==500


def test_owner_two_full_11_day_slips_with_deductions_and_feed():
    from test_v446_bill_layout import bill, count_pages
    from app.services.pdf_statements import build_farmer_bills_pdf
    entry=bill('2026-12-21',11)
    entry['snapshot'].update(feed_lines=[
        {'date':'2026-12-22','amount':'600','items':[{'product':'हिरा','quantity':'0.5','unit':'BAG','amount':'600'}]},
        {'date':'2026-12-26','amount':'620','items':[{'product':'कांडी','quantity':'0.5','unit':'BAG','amount':'620'}]}],
        difference_amount='100',advance_principal='200',advance_interest='50',application_charges='1',
        ghasara_litres='1.128',ghasara_amount='45.10',total_earnings='4610',total_deductions='1629.10',
        final_payable='2980.90',advance_outstanding_after='10000')
    assert count_pages(build_farmer_bills_pdf('चाचणी डेअरी',[entry,entry]))==1
    assert count_pages(build_farmer_bills_pdf('चाचणी डेअरी',[entry],compact=False))==1
