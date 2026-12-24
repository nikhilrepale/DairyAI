from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import (Dairy, User, Customer, DairyRuleAccess, DairyKapatVersion,
                        FarmerAnamatRule, DairyBakshisRule, FarmerBakshisRule,
                        FarmerMilkDifference, FarmerLitreGhasara)
from app.services.kapat import KapatSpec, KapatBook, require_ready, managed_anamat, interest_for
from app.services.bakshis import quote
from app.services.finance_v39 import TermAdjustments
from app.services.bill_presentation import farmer_milk_line

DAY=date(2027,1,1)
OLD=date(2026,12,31)
END=date(2027,1,10)

@pytest.fixture
def dbx():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        d=Dairy(name='A',dairy_code='a')
        other=Dairy(name='B',dairy_code='b')
        u=User(name='Admin',password_hash='x')
        db.add_all([d,other,u]);db.flush()
        f=Customer(dairy_id=d.id,name='Farmer',code='1')
        db.add(f);db.flush()
        yield db,d,other,u,f
    engine.dispose()

def version(db,d,u,spec,day=DAY):
    db.add(DairyKapatVersion(dairy_id=d.id,effective_from=day,definition=spec.model_dump(mode='json'),
                            approved_by=u.id,approval_note='Owner reviewed demo bill'))
    db.flush()

def test_auto_anamat_rate_and_frozen_quote(dbx):
    db,d,other,u,f=dbx
    version(db,d,u,KapatSpec(enabled=['anamat','bonus'],anamat_rate=2,bonus_rate='1.5'))
    row=SimpleNamespace(dairy_id=d.id,farmer_id=f.id,milk_type='cow',collection_date=DAY)
    rate,amount,meta=quote(db,row,D(42),D(10))
    assert (rate,amount,meta['bakshis_withheld'])==(D('43.5'),D(435),D(15))
    shown=farmer_milk_line(dict(litres='10',rate=rate,amount=amount,**meta))
    assert D(shown['rate'])==42 and D(shown['amount'])==420
    db.add(FarmerAnamatRule(dairy_id=d.id,farmer_id=f.id,effective_from=DAY,per_litre=0));db.flush()
    rate,amount,meta=quote(db,row,D(42),D(10))
    assert (rate,amount,meta['bakshis_withheld'])==(D('43.5'),D(435),D(0))
    row.collection_date=OLD
    assert quote(db,row,D(42),D(10))[0]==42
    row.collection_date=DAY
    assert quote(db,row,D(42),D(10),SimpleNamespace(**meta))[0]==D('43.5')

def test_version_and_gate_tenant_isolation(dbx):
    db,d,other,u,f=dbx
    db.add(DairyRuleAccess(dairy_id=d.id,onboarding={'ready':False}));db.flush()
    with pytest.raises(HTTPException) as error:require_ready(db,d.id)
    assert error.value.status_code==409
    require_ready(db,other.id)
    version(db,d,u,KapatSpec(enabled=['bonus'],bonus_rate=1))
    version(db,d,u,KapatSpec(enabled=['interest'],interest_rate=12),END)
    book=KapatBook(db,d.id)
    assert book.at(OLD) is None and book.at(DAY).has('bonus') and book.at(END).has('interest')
    assert KapatBook(db,other.id).at(DAY) is None
    db.get(DairyRuleAccess,d.id).onboarding={'ready':True};db.flush()
    require_ready(db,d.id)

def test_disabled_rules_stop_new_charges_without_deleting_records(dbx):
    db,d,other,u,f=dbx
    db.add_all([FarmerMilkDifference(dairy_id=d.id,customer_id=f.id,effective_from=OLD,per_litre=-1,note='',created_by=u.id),
        FarmerLitreGhasara(dairy_id=d.id,customer_id=f.id,effective_from=OLD,base_litres=100,deduction_litres=1,created_by=u.id)])
    version(db,d,u,KapatSpec(enabled=[]))
    line=dict(date=str(DAY),litres='100',amount='4200',scan_row_id=None)
    adjustments=TermAdjustments(db,d.id,DAY,END)
    assert adjustments.difference(f.id,[line])[0]==0
    assert adjustments.ghasara(f.id,[line])[:2]==(0,0)
    assert db.query(FarmerMilkDifference).count()==db.query(FarmerLitreGhasara).count()==1

def test_interest_basis_and_disabled_and_explicit_override():
    kwargs=dict(principal=D(10000),outstanding=D(5000),override=None,days=D(10),duration=D(10))
    annual=KapatSpec(enabled=['interest'],interest_rate=12,interest_basis='ANNUAL',day_count='ACTUAL_360')
    term=KapatSpec(enabled=['interest'],interest_rate=1,interest_basis='PER_TERM')
    assert interest_for(annual,**kwargs)==D(6000)/360
    assert interest_for(term,**kwargs)==50
    assert interest_for(term,**dict(kwargs,override=D(2)))==100
    assert interest_for(KapatSpec(),**dict(kwargs,override=D(2)))==0

def test_gross_chart_and_manual_modes(dbx):
    db,d,other,u,f=dbx
    version(db,d,u,KapatSpec(enabled=['bonus'],bonus_mode='MANUAL',chart_basis='GROSS',bonus_rate='1.5'))
    db.add(FarmerBakshisRule(dairy_id=d.id,farmer_id=f.id,effective_from=DAY,mode='DEFERRED'));db.flush()
    row=SimpleNamespace(dairy_id=d.id,farmer_id=f.id,milk_type='cow',collection_date=DAY)
    rate,amount,meta=quote(db,row,D('43.5'),D(10))
    assert rate==D('43.5') and meta['bakshis_withheld']==15
    assert D(farmer_milk_line(dict(litres='10',rate=rate,amount=amount,**meta))['rate'])==42

def test_settlement_anamat_matches_auto_selection(dbx):
    from app.services.settlements import SettlementService
    db,d,other,u,f=dbx
    version(db,d,u,KapatSpec(enabled=['anamat','bonus'],anamat_rate=2,bonus_rate='1.5'))
    lines=[dict(date=str(DAY),milk_type='cow',litres='10',amount='435')]
    amount,_=SettlementService(db,d.id)._anamat_for_lines(None,lines,f.id)
    assert amount==20
    db.add(FarmerAnamatRule(dairy_id=d.id,farmer_id=f.id,effective_from=DAY,per_litre=0))
    db.flush()
    amount,_=SettlementService(db,d.id)._anamat_for_lines(None,lines,f.id)
    assert amount==0

def test_demo_bill_uses_real_chart_and_recovery_without_posting(dbx,monkeypatch):
    from app.services.kapat_preview import KapatPreview,kapat_preview
    from app.services.rate_charts import RateChartService
    from app.models import CustomerBill,LedgerEntry,V3Notification
    db,d,other,u,f=dbx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    chart_service=RateChartService(db,d.id,u.id)
    chart=chart_service.create_draft(dict(name='Cow',milk_type='cow',chart_type='FIXED_RATE',
        effective_from=DAY,fixed_rate=D(42),entries=[]))
    chart_service.activate(chart.id)
    base=KapatPreview(definition=KapatSpec(enabled=['anamat','bonus'],anamat_rate=2,bonus_rate='1.5'),chart_id=chart.id)
    preview=kapat_preview(db,d.id,base)
    assert [D(row['payable']) for row in preview['samples']]==[D(4350),D(4000)]
    assert D(preview['samples'][1]['reserve'])==150
    assert len(preview['samples'][1]['bill']['milk_lines'])==10
    assert D(preview['samples'][1]['bill']['bill_breakdown']['net_difference'])==0
    assert kapat_preview(db,d.id,base)['digest']==preview['digest']
    many=base.model_copy(update={'definition':KapatSpec(enabled=['anamat','bonus','quantity','difference','interest','advance','digital'],anamat_rate=2,bonus_rate='1.5',interest_rate=12),
        'deduction_litres':D(1),'difference':D(-1),'advance':D(10000),'installment':D(50),'fee':D(10)})
    adjusted=kapat_preview(db,d.id,many)
    assert adjusted['digest']!=preview['digest']
    assert D(adjusted['samples'][1]['bill']['bill_breakdown']['net_difference'])==0
    assert D(adjusted['samples'][1]['payable']) < D(4000)
    assert db.query(CustomerBill).count()==db.query(LedgerEntry).count()==db.query(V3Notification).count()==0
