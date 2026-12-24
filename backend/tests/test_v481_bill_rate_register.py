"""Actual isolated database tests, using the user's chart cells and production entry/export paths."""
from datetime import date,timedelta
from decimal import Decimal as D
from pathlib import Path
from uuid import uuid4
import os
import pytest
from fastapi import HTTPException
from app.models import (Customer, CenterFarmer, DairyCenter, DairyBakshisRule, FarmerBakshisRule,
    FarmerAnamatRule, FarmerMilkDifference, Advance, MilkRateChart, V3MilkCollection, V3MilkValuation,
    V3MilkQualityTest, V3Notification, CustomerBill, ScanRow)
from app.routes.owner_workflow import ManualCreateIn, add_manual_to_check, SendIn, send_ready
from app.routes.experience import (FinalizeBillingIn, finalize_billing, bill_preview,
    download_finalized_bills_pdf, download_settlement_excel, ManualMilkIn, manual_milk)
from app.services.rate_charts import RateChartService, RateChartError
from app.services.term_rate_update import replace_term_chart
from app.services.open_term_bakshis import apply_saved_bakshis
from test_v381_billing_v3_reconciliation import fx

START=date(2026,12,21)
END=date(2026,12,23)
REST=date(2026,12,24)
LAST=date(2026,12,31)

# A complete rectangular subset of the user's supplied matrix, not a guessed
# linear formula. Rates are deliberately different at different quality cells.
def chart_config():
    return dict(name='Verified cow chart',milk_type='cow',purpose='PURCHASE',
        chart_type='FAT_SNF_MATRIX',match_policy='EXACT_MATCH',effective_from=START,
        effective_to=None,entries=[dict(fat_value=D(fat),snf_value=D(snf),rate=D(rate))
        for snf,rates in [('8.0',('40','40.9','41.5')),('8.3',('40.3','41.2','41.8')),('8.5',('40.5','41.4','42'))]
        for fat,rate in zip(('3.0','3.3','3.5'),rates)])

def setup(db,ctx,a):
    ctx.dairy.name='नमुना डेअरी (चाचणी - भरणा नाही)'
    a.name='सुनिता पाटील';a.code='1'
    b=Customer(dairy_id=ctx.dairy.id,name='सुरेश जाधव',code='2',payout_method='CASH')
    c=DairyCenter(dairy_id=ctx.dairy.id,code='TEST',name='नमुना केंद्र')
    db.add_all([b,c]);db.flush()
    for f in (a,b):
        f.center_id=c.id
        db.add(CenterFarmer(dairy_id=ctx.dairy.id,center_id=c.id,farmer_id=f.id))
    db.add_all([DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=START,per_litre=D('1.50'),chart_basis='BASE'),
        FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=a.id,effective_from=START,mode='DEFERRED'),
        FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=b.id,effective_from=START,mode='IMMEDIATE'),
        FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=a.id,effective_from=START,per_litre=D('2')),
        FarmerMilkDifference(dairy_id=ctx.dairy.id,customer_id=b.id,effective_from=START,per_litre=D('0.5'),created_by=ctx.user.id),
        Advance(dairy_id=ctx.dairy.id,customer_id=a.id,principal=D('1000'),outstanding=D('1000'),
            installment=D('100'),term_interest_rate=D('1.1'),advance_date=START,created_by=ctx.user.id)])
    service=RateChartService(db,ctx.dairy.id,ctx.user.id)
    chart=service.save_and_activate(chart_config(),None);db.commit()
    return b,c,service,chart

def entry(db,ctx,f,c,day,shift,qty,fat='3.5',snf='8.5'):
    body=ManualCreateIn(roll=f.code,expected_farmer_id=f.id,center_id=c.id,collection_date=day,
        shift=shift,milk_type='cow',quantity_litres=qty,fat=fat,snf=snf,input_precision=1,
        client_request_id=str(uuid4()),submission_mode='REVIEW',payload_schema_version=2)
    out=add_manual_to_check(body,ctx,db)
    assert out['stage']!='SENT'
    # Lost response and replay must not create duplicate milk.
    assert add_manual_to_check(body,ctx,db)['id']==out['id']
    return out

def test_actual_bill_rate_replace_repair_and_split(fx,monkeypatch):
    db,ctx,a=fx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:END)
    b,c,service,chart=setup(db,ctx,a)
    bad=ManualCreateIn(roll=a.code,expected_farmer_id=a.id,center_id=c.id,collection_date=START,
        shift='morning',milk_type='cow',quantity_litres='22',fat=None,snf='8.5',input_precision=1,
        client_request_id=str(uuid4()),submission_mode='REVIEW',payload_schema_version=2)
    with pytest.raises(HTTPException):add_manual_to_check(bad,ctx,db)
    assert db.query(V3MilkCollection).count()==0
    db.rollback()
    # A failed chart lookup must not leave a partially saved collection.
    with pytest.raises(HTTPException):entry(db,ctx,a,c,START,'morning','22','3.1','8.5')
    assert db.query(V3MilkCollection).count()==0
    for i in range(3):
        day=START+timedelta(days=i)
        for f in (a,b):
            entry(db,ctx,f,c,day,'morning','22' if i==0 else '20','3.5','8.5')
            entry(db,ctx,f,c,day,'evening','10','3.0','8.0')
        assert send_ready(SendIn(collection_date=day),ctx,db)['sent']==4
        assert send_ready(SendIn(collection_date=day),ctx,db)['sent']==0
    assert db.query(V3MilkCollection).count()==12
    assert db.query(V3Notification).count()==12
    # Reproduce v480 corruption: the base rate overwrote the immediate premium.
    value=db.query(V3MilkValuation).join(V3MilkCollection).filter(
        V3MilkCollection.farmer_id==b.id,V3MilkCollection.collection_date==START,
        V3MilkCollection.shift=='morning').one()
    value.rate_per_litre=D('42'); value.amount=D('924');db.commit()
    assert bill_preview(ctx,START,END,db)['v3_issue_counts']['RATE_MISMATCH']==1
    repair=apply_saved_bakshis(db,ctx,END)
    assert repair['rows']==1 and D(repair['increase'])==D('33')
    apply_saved_bakshis(db,ctx,END,repair['digest'])
    assert value.rate_per_litre==D('43.50') and value.amount==D('957')
    # Replacing the chart must use the frozen signed adjustment, including old entries.
    chart=replace_term_chart(service,chart_config(),chart.id);db.commit()
    assert value.rate_per_litre==D('43.50')
    assert '43.50' in db.query(V3Notification).filter_by(farmer_id=b.id,kind='RATE_CHANGED').one().message
    assert '42.00' in db.query(V3Notification).filter_by(farmer_id=a.id,kind='RATE_CHANGED').one().message
    p=bill_preview(ctx,START,END,db);assert not p['unreconciled_v3_count']
    rows={r['customer_id']:r for r in p['bills']}
    # 62L at 42, 30L at 40. Immediate premium on all 92L.
    assert D(rows[a.id]['litres'])==92 and D(rows[a.id]['milk_amount'])==3942 and D(rows[a.id]['bakshis_withheld'])==138
    assert D(rows[b.id]['milk_amount'])==3942 and D(rows[a.id]['anamat_amount'])==184
    assert D(rows[a.id]['advance_principal'])==0 and D(rows[a.id]['advance_interest'])==3
    assert D(rows[a.id]['payable'])==3617 and D(rows[b.id]['payable'])==3988 and D(rows[b.id]['difference_amount'])==46
    first=finalize_billing(FinalizeBillingIn(start=START,end=END,early_close=True),ctx,db)
    pid=first['period_id']
    assert finalize_billing(FinalizeBillingIn(start=START,end=END,early_close=True),ctx,db)['already_finalized']
    assert db.query(CustomerBill).count()==2
    pdf=download_finalized_bills_pdf(pid,ctx,None,db).body
    detail=download_finalized_bills_pdf(pid,ctx,a.id,db,layout='detail').body
    xl=download_settlement_excel(pid,ctx,db).body
    assert pdf.startswith(b'%PDF') and detail.startswith(b'%PDF') and xl.startswith(b'PK')
    if os.getenv('DAIRYAI_V481_SAMPLE_DIR'):
        out=Path(os.environ['DAIRYAI_V481_SAMPLE_DIR'])
        # Test-only snapshots for rendering the actual farmer UI. Not credentials.
        import json
        from app.routes.ecosystem import _bill_snapshot_with_words
        (out/'sample_snapshots.json').write_text(json.dumps([
            {'id':bill.id,'period_id':pid,'start':str(START),'end':str(END),
            'snapshot':_bill_snapshot_with_words(bill.snapshot)}
            for bill in db.query(CustomerBill).filter_by(period_id=pid).order_by(CustomerBill.customer_id).all()],ensure_ascii=False))
        (out/'DairyAI_v481_sample_3day_bills.pdf').write_bytes(pdf)
        (out/'DairyAI_v481_sample_farmer_advance.pdf').write_bytes(detail)
        (out/'DairyAI_v481_sample_settlement.xlsx').write_bytes(xl)
    # Closed term may never be repriced.
    with pytest.raises(RateChartError):replace_term_chart(service,chart_config(),chart.id)
    db.rollback()
    assert db.query(CustomerBill).count()==2

def test_v2_chart_replacement_and_mismatch(fx,monkeypatch):
    db,ctx,a=fx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:END)
    b,c,service,chart=setup(db,ctx,a)
    out=manual_milk(ManualMilkIn(customer_id=b.id,collection_date=START,session='morning',
        quantity=D('22'),fat=D('3.5'),snf=D('8.5')),ctx,db)
    assert D(out['rate'])==D('43.5')
    r=db.query(ScanRow).filter_by(customer_id=b.id).one()
    chart=replace_term_chart(service,chart_config(),chart.id);db.commit()
    assert r.rate_per_litre==D('43.5') and r.calculated_amount==D('957')
    r.rate_per_litre=D('42');r.calculated_amount=D('924');r.amount=D('924');db.commit()
    assert bill_preview(ctx,START,END,db)['v3_issue_counts']['RATE_MISMATCH']==1
    p=apply_saved_bakshis(db,ctx,END);assert p['rows']==1
    apply_saved_bakshis(db,ctx,END,p['digest'])
    assert r.rate_per_litre==D('43.5') and r.calculated_amount==D('957')
    assert bill_preview(ctx,START,END,db)['unreconciled_v3_count']==0
