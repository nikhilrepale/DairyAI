"""Three-day what-if billing, no mutation, and effective-dated Anamat."""
from datetime import date,timedelta
from copy import deepcopy
from decimal import Decimal as D
from io import BytesIO
from types import SimpleNamespace
from pathlib import Path

import pytest
from fastapi import HTTPException
from openpyxl import load_workbook
from sqlalchemy import text
from alembic.migration import MigrationContext
from alembic.operations import Operations
import importlib.util

from test_v381_billing_v3_reconciliation import fx,v3
from app.models import (Customer,CustomerBill,BillingPeriod,FarmerMasterProfile,FarmerAnamatRule,
    V3MilkValuation,V3MilkCollection,V3Notification,V3OutboxEvent,AnamatEntry,LedgerEntry,
    Advance,AdvanceRepayment,DairyFinancialPolicy,MilkBonusAward,MilkRateChart)
from app.routes.experience import TrialBillRequest,trial_bill,trial_bill_options,finalize_billing,DateRange
from app.routes.centers import OwnerFarmerCompleteEdit,update_complete_farmer,farmer_profile
from app.services.settlements import SettlementService

START,END=date(2026,12,21),date(2026,12,23)
NEXT=date(2027,1,1)

@pytest.fixture
def trial_day(monkeypatch):
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:END)
    monkeypatch.setattr('app.services.bakshis.today',lambda:END)

def _state(db):
    models=[CustomerBill,BillingPeriod,V3MilkValuation,V3MilkCollection,V3Notification,V3OutboxEvent,
            AnamatEntry,LedgerEntry,Advance,AdvanceRepayment,MilkBonusAward,FarmerAnamatRule]
    return {m.__name__:[tuple(str(getattr(r,c.name)) for c in m.__table__.columns)
                        for r in db.query(m).order_by(m.id).all()] for m in models}

def test_three_days_pdf_excel_and_no_posting(fx,trial_day,tmp_path):
    db,ctx,first=fx
    second=Customer(dairy_id=ctx.dairy.id,code='4',name='चाचणी तात्काळ',payout_method='CASH')
    db.add(second);db.flush()
    ids=first.id,second.id
    for fid,category in zip(ids,['COW1','COW2']):
        db.add(FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=fid,milk_category=category,bachat_per_litre=0))
    for day in (START,START+timedelta(days=1),END):
        for farmer in (first,second):
            row=v3(db,ctx,farmer,day=day)
            val=db.query(V3MilkValuation).filter_by(collection_id=row.id).one()
            val.rate_per_litre=D('42');val.amount=D('420')
            db.add(V3Notification(dairy_id=ctx.dairy.id,farmer_id=farmer.id,collection_id=row.id,kind='MILK_CONFIRMED',title='Milk entry',message='10 L, INR 42/L, INR 420'))
    db.commit()
    before=_state(db)
    options=trial_bill_options(ctx,db)
    assert options['start']==str(START) and options['end']==str(END)
    assert len(options['farmers'])==2
    req=TrialBillRequest(start=START,end=END,bonus_per_litre='1.50',rows=[
        {'farmer_id':ids[0],'bakshis_mode':'DEFERRED','anamat_per_litre':'2','difference_per_litre':'0.50'},
        {'farmer_id':ids[1],'bakshis_mode':'IMMEDIATE','anamat_per_litre':'0'}])
    out=trial_bill(req,ctx,db)
    assert out['can_export'],out
    a,b=out['bills']
    assert D(a['milk_amount'])==1305 and D(a['anamat_amount'])==60 and D(a['difference_amount'])==15
    assert D(a['difference_rate'])==D('0.50') and D(a['payable'])==1215
    assert D(b['milk_amount'])==1305 and D(b['anamat_amount'])==0 and D(b['payable'])==1305
    assert D(b['trial_original_milk_amount'])==1260 and D(b['trial_milk_price_change'])==45
    assert all(D(r['rate'])==D('43.50') for r in b['milk_lines'])
    assert D(a['bakshis_withheld'])==45
    export=req.model_copy(update={'expected_digest':out['digest']})
    pdf=trial_bill(export,ctx,db,format='pdf')
    xlsx=trial_bill(export,ctx,db,format='xlsx')
    assert pdf.body.startswith(b'%PDF-')
    book=load_workbook(BytesIO(xlsx.body),read_only=True)
    assert 'TRIAL' in book.sheetnames[0]
    sheet=list(book.active.values)
    assert 'TRIAL - NOT FOR PAYMENT' in sheet[0]
    assert sheet[1][sheet[0].index('Anamat Savings')]==60
    assert sheet[2][sheet[0].index('Final Payable')]==1305
    assert 'SAMPLE ONLY' in sheet[1][sheet[0].index('TRIAL - NOT FOR PAYMENT')]
    (tmp_path/'trial.pdf').write_bytes(pdf.body)
    (tmp_path/'trial.xlsx').write_bytes(xlsx.body)
    assert _state(db)==before
    with pytest.raises(HTTPException) as e:finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert e.value.status_code==422
    db.rollback()
    # In the real bill original sent rates still apply; no trial data has been posted.
    real=SettlementService(db,ctx.dairy.id).term_preview(START,date(2026,12,31))
    assert [D(x['milk_amount']) for x in real['bills']]==[D('1260'),D('1260')]
    assert all(D(x['anamat_amount'])==0 for x in real['bills'])
    val=db.query(V3MilkValuation).first();val.rate_per_litre=D('43');val.amount=D('430');db.commit()
    with pytest.raises(HTTPException) as e:trial_bill(export,ctx,db,format='xlsx')
    assert e.value.status_code==409


def test_trial_blocks_pending_and_wrong_tenant(fx,trial_day):
    db,ctx,farmer=fx
    v3(db,ctx,farmer,day=START,delivery='READY');db.commit()
    req=TrialBillRequest(start=START,end=END,bonus_per_litre=1.5)
    p=trial_bill(req,ctx,db)
    assert p['pending_count']==1 and not p['can_export']
    with pytest.raises(HTTPException) as e:trial_bill(req,ctx,db,format='pdf')
    assert e.value.status_code==409
    db.rollback()
    invalid=TrialBillRequest(start=START,end=END,bonus_per_litre=1.5,rows=[{'farmer_id':999}])
    with pytest.raises(HTTPException) as e:trial_bill(invalid,ctx,db)
    assert e.value.status_code==404


def test_anamat_history_and_zero_override(fx,trial_day):
    db,ctx,farmer=fx
    ctx.membership=SimpleNamespace(role='OWNER')
    db.add(FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=farmer.id,bachat_per_litre=D('2'),financial_effective_from=START))
    db.add(DairyFinancialPolicy(dairy_id=ctx.dairy.id,created_by=ctx.user.id,version=1,
           effective_from=START,anamat_enabled=True,anamat_rate=D('1')))
    v3(db,ctx,farmer,day=START)
    v3(db,ctx,farmer,day=NEXT)
    db.commit()
    p=update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(name=farmer.name,milk_category='COW1',
          bachat_per_litre='0',expected_version=1),ctx,db)
    assert farmer_profile(farmer.id,ctx,db)['anamat_scheduled_from']==str(NEXT)
    from app.services.anamat_rules import current_anamat_rate
    profile=db.query(FarmerMasterProfile).filter_by(farmer_id=farmer.id).one()
    assert current_anamat_rate(db,ctx.dairy.id,farmer.id,profile)==D('2')
    svc=SettlementService(db,ctx.dairy.id)
    assert D(svc.term_preview(START,date(2026,12,31))['bills'][0]['anamat_amount'])==20
    assert D(svc.term_preview(NEXT,date(2027,1,10))['bills'][0]['anamat_amount'])==0
    p=update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(name=farmer.name,milk_category='COW1',
          bachat_per_litre='3',expected_version=p['version'],anamat_apply_current_term=True),ctx,db)
    assert D(SettlementService(db,ctx.dairy.id).term_preview(START,date(2026,12,31))['bills'][0]['anamat_amount'])==30
    assert db.query(AnamatEntry).count()==0
    db.add(BillingPeriod(dairy_id=ctx.dairy.id,start_date=START,end_date=date(2026,12,31),status='FINALIZED'));db.commit()
    with pytest.raises(HTTPException) as e:update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
        name=farmer.name,milk_category='COW1',bachat_per_litre='4',expected_version=p['version'],
        anamat_apply_current_term=True),ctx,db)
    assert e.value.status_code==409


def test_additive_migration_preserves_legacy_positive(fx):
    db,ctx,farmer=fx
    db.add(FarmerMasterProfile(dairy_id=ctx.dairy.id,farmer_id=farmer.id,bachat_per_litre=D('2.125')))
    db.commit();db.execute(text('DROP TABLE farmer_anamat_rules'));db.commit()
    path=Path(__file__).resolve().parents[1]/'migrations/versions/a47800000001_anamat_history.py'
    spec=importlib.util.spec_from_file_location('migration478',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    with Operations.context(MigrationContext.configure(db.connection())):
        module.upgrade()
        assert db.query(FarmerAnamatRule).one().per_litre==D('2.125')
        assert db.query(FarmerAnamatRule).one().effective_from==date(1900,1,1)
        with pytest.raises(RuntimeError):module.downgrade()
    db.commit()


def test_trial_mixed_frozen_rates_not_double_premium(fx,trial_day):
    db,ctx,farmer=fx
    db.query(MilkRateChart).filter_by(dairy_id=ctx.dairy.id).one().fixed_rate=D('42')
    for day in (START,END):
        r=v3(db,ctx,farmer,day=day)
        v=db.query(V3MilkValuation).filter_by(collection_id=r.id).one()
        if day==END:
            v.rate_per_litre=D('43.50');v.amount=D('435')
            v.bakshis_mode='IMMEDIATE';v.bakshis_rate=D('1.50')
            v.bakshis_added_to_chart=True;v.bakshis_rate_adjustment=D('1.50')
        else:
            v.rate_per_litre=D('42');v.amount=D('420')
    db.commit()
    req=TrialBillRequest(start=START,end=END,bonus_per_litre=D('1.5'),rows=[
        {'farmer_id':farmer.id,'bakshis_mode':'IMMEDIATE','anamat_per_litre':0}])
    result=trial_bill(req,ctx,db)['bills'][0]
    assert D(result['milk_amount'])==870 and D(result['trial_milk_price_change'])==15
    assert [D(x['rate']) for x in result['milk_lines']]==[D('43.5')]*2
    assert db.query(V3MilkValuation).filter_by(bakshis_mode='IMMEDIATE').one().amount==435


def test_actual_bonus_policy_suggests_next_unpriced_day(fx,trial_day):
    from app.routes.experience import get_bakshis_policy
    db,ctx,farmer=fx
    v3(db,ctx,farmer,day=END);db.commit()
    assert get_bakshis_policy(ctx,db)['next_allowed_from']=='2026-12-24'
