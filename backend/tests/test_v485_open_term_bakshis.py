"""Owner rate settings: truthful dates and digest-confirmed application from open start."""
from datetime import date
from decimal import Decimal as D

import pytest
from fastapi import HTTPException
from test_v381_billing_v3_reconciliation import fx
from test_v479_live_split import make_milk
from app.models import (BillingPeriod, Customer, CustomerBill, DairyBakshisRule,
                        FarmerBakshisRule, MilkRateChart, V3MilkValuation, V3Notification)
from app.routes.experience import (OpenTermPolicyIn, BakshisPolicyIn, get_bakshis_policy,
                                  apply_open_term_policy, put_bakshis_policy, finalize_billing,
                                  FinalizeBillingIn, bill_preview)

START=date(2026,12,21)
CLOSE=date(2026,12,23)
TODAY=date(2026,12,24)
TOMORROW=date(2026,12,25)
END=date(2026,12,31)
NEXT=date(2027,1,1)


@pytest.fixture
def clock(monkeypatch):
    now=[TODAY]
    monkeypatch.setattr('app.services.bakshis.today',lambda:now[0])
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:now[0])
    return now


def rule(db,ctx,day,rate='1.50',basis='BASE'):
    db.add(DairyBakshisRule(dairy_id=ctx.dairy.id,effective_from=day,
                            per_litre=D(rate),chart_basis=basis))


def pref(db,ctx,farmer,mode='IMMEDIATE',day=TOMORROW):
    db.add(FarmerBakshisRule(dairy_id=ctx.dairy.id,farmer_id=farmer.id,effective_from=day,mode=mode))


def value(db,ctx,farmer,day):
    row=make_milk(db,ctx,farmer,day)
    return db.query(V3MilkValuation).filter_by(collection_id=row.id).one()


def direct(ctx,db,rate='1.50',digest=None,basis='BASE'):
    from app.services.open_term_bakshis import apply_saved_bakshis
    policy=OpenTermPolicyIn(per_litre=D(rate),chart_basis=basis,expected_digest=digest)
    with pytest.raises(HTTPException) as denied:
        apply_open_term_policy(policy,ctx,db)
    assert denied.value.status_code==403
    # Exercise historical repricing safeguards directly, without re-enabling owner policy writes.
    return apply_saved_bakshis(db,ctx,TODAY,digest,proposed_policy=policy)


def test_active_and_scheduled_dates_are_not_editor_date(fx,clock):
    db,ctx,f=fx
    rule(db,ctx,START,'1.25');rule(db,ctx,TOMORROW,'1.50')
    value(db,ctx,f,TODAY);db.commit()
    state=get_bakshis_policy(ctx,db)
    assert state['active_rule']['effective_from']==str(START)
    assert D(state['active_rule']['per_litre'])==D('1.25')
    assert [r['effective_from'] for r in state['scheduled_rules']]==[str(TOMORROW)]
    assert state['next_allowed_from']==str(TOMORROW)
    assert state['open_term']==dict(start=str(START),end=str(END),available=True)
    # Ordinary schedule remains protected from unauthorized retroactive edits.
    with pytest.raises(HTTPException):
        put_bakshis_policy(BakshisPolicyIn(per_litre=D('1.5'),effective_from=START),ctx,db)


def test_direct_rate_repairs_existing_entries_without_future_date(fx,clock):
    db,ctx,a=fx
    b=Customer(dairy_id=ctx.dairy.id,code='4',name='Deferred',payout_method='CASH')
    db.add(b);db.flush()
    pref(db,ctx,a);pref(db,ctx,b,'DEFERRED')
    # No current rate, tomorrow's saved rule and an independent January change.
    rule(db,ctx,TOMORROW,'1.25');rule(db,ctx,NEXT,'2.00')
    va=value(db,ctx,a,date(2026,12,22));vb=value(db,ctx,b,date(2026,12,22))
    db.query(MilkRateChart).one().fixed_rate=D('42.60')
    for val in (va,vb):val.rate_per_litre=D('42.60');val.amount=D('426.00')
    db.commit()
    state=get_bakshis_policy(ctx,db)
    assert state['active_rule'] is None
    preview=direct(ctx,db)
    assert preview['start']==str(START) and preview['term_end']==str(END)
    assert preview['settings_date']==str(TOMORROW)
    assert preview['rows']==2 and D(preview['increase'])==15
    assert preview['scheduled_dates_changed']==[str(TOMORROW)]
    assert db.query(V3Notification).count()==0 and va.amount==426 and vb.amount==426
    assert db.query(DairyBakshisRule).count()==2
    # Stale preview after a rule change must not mutate anything.
    later=db.query(DairyBakshisRule).filter_by(effective_from=NEXT).one()
    later.per_litre=D('2.10');db.commit()
    with pytest.raises(HTTPException) as exc:direct(ctx,db,digest=preview['digest'])
    assert exc.value.status_code==409
    db.rollback()
    preview=direct(ctx,db)
    result=direct(ctx,db,digest=preview['digest'])
    assert result['applied']
    assert va.rate_per_litre==D('44.10') and va.amount==441 and va.bakshis_withheld==0
    assert vb.rate_per_litre==D('44.10') and vb.amount==441 and vb.bakshis_withheld==15
    assert db.query(V3Notification).count()==1
    assert '44.10' in db.query(V3Notification).one().message
    bills=bill_preview(ctx,START,CLOSE,db)['bills']
    assert next(r for r in bills if r['customer_id']==a.id)['farmer_receipt']['milk_lines'][0]['rate']=='44.1000'
    deferred=next(r for r in bills if r['customer_id']==b.id)['farmer_receipt']
    assert D(deferred['milk_lines'][0]['rate'])==D('42.60')
    assert 'बक्षीस' not in str(deferred['bill_breakdown']['deductions'])
    active=get_bakshis_policy(ctx,db)['active_rule']
    assert active['effective_from']==str(START) and D(active['per_litre'])==D('1.5')
    assert db.query(DairyBakshisRule).filter_by(effective_from=TOMORROW).one().per_litre==D('1.5')
    assert db.query(DairyBakshisRule).filter_by(effective_from=NEXT).one().per_litre==D('2.10')
    assert direct(ctx,db)['rows']==0


def test_reconciled_identical_rules_show_continuous_effective_date(fx,clock):
    db,ctx,f=fx
    rule(db,ctx,CLOSE,'1.25');rule(db,ctx,TOMORROW,'1.5')
    db.commit()
    preview=direct(ctx,db)
    direct(ctx,db,digest=preview['digest'])
    assert get_bakshis_policy(ctx,db)['active_rule']['effective_from']==str(START)
    clock[0]=TOMORROW
    assert get_bakshis_policy(ctx,db)['active_rule']['effective_from']==str(START)


def test_early_close_protects_history_and_start_moves_to_24th(fx,clock):
    db,ctx,f=fx
    clock[0]=CLOSE
    pref(db,ctx,f,day=START)
    value(db,ctx,f,START);db.commit()
    final=finalize_billing(FinalizeBillingIn(start=START,end=CLOSE,early_close=True),ctx,db)
    frozen=db.query(CustomerBill).filter_by(period_id=final['period_id']).one()
    original=dict(frozen.snapshot)
    clock[0]=TODAY
    latest=value(db,ctx,f,TODAY);db.commit()
    preview=direct(ctx,db)
    assert preview['start']==str(TODAY) and preview['rows']==1
    direct(ctx,db,digest=preview['digest'])
    assert latest.amount==435 and frozen.snapshot==original
    assert db.query(DairyBakshisRule).one().effective_from==TODAY
    assert get_bakshis_policy(ctx,db)['open_term']['start']==str(TODAY)


def test_future_priced_entry_and_reduction_are_rejected(fx,clock):
    db,ctx,f=fx
    pref(db,ctx,f)
    val=value(db,ctx,f,TODAY)
    val.rate_per_litre=D('45');val.amount=D('450')
    db.commit()
    with pytest.raises(HTTPException,match='reduce'):
        direct(ctx,db)
    db.rollback()
    assert val.amount==450 and db.query(DairyBakshisRule).count()==0
    value(db,ctx,f,TOMORROW);db.commit()
    with pytest.raises(HTTPException,match='future-dated'):
        direct(ctx,db)
    db.rollback()
    assert db.query(DairyBakshisRule).count()==0


def test_first_rule_can_be_saved_without_entries_or_farmer_preferences(fx,clock):
    db,ctx,f=fx
    preview=direct(ctx,db)
    assert preview['rows']==0 and preview['start']==str(START)
    direct(ctx,db,digest=preview['digest'])
    assert db.query(DairyBakshisRule).one().effective_from==START
