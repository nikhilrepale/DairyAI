"""Configurable settlement rules remain isolated from milk and finalized receipts."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

from app.services.business_rules import RuleSpec, Version, evaluate
from app.services.recovery import allocate
from app.services.bill_presentation import farmer_bill, bill_breakdown
from app.routes import business_rules as rules
from app.routes.experience import bill_preview, finalize_billing, FinalizeBillingIn
from app.models import (Dairy, Customer, CustomerBill, DairyRuleVersion, DairyRuleAccountEvent,
                        BillingPeriod, V3MilkValuation, V3Notification, AnamatEntry)
from test_v381_billing_v3_reconciliation import fx, v3

START=date(2026,12,21); TODAY=date(2026,12,24); END=date(2026,12,31)

@pytest.fixture
def clock(monkeypatch):
    now=[TODAY]
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:now[0])
    return now

def spec(kind,amount,**kw):
    return RuleSpec(name=kw.pop('name',kind),kind=kind,
                    operator=kw.pop('operator','RATIO' if kind=='QUANTITY' else 'PER_LITRE'),
                    amount=D(amount),**kw)

def add(db,ctx,spec,day=START,key=None,approve=True):
    draft=rules.owner_draft(rules.Draft(rule_key=key,effective_from=day,definition=spec),ctx,db)
    if approve:
        out=rules.owner_preview(rules.Preview(version_ids=[draft['id']]),ctx,db)
        rules.activate(draft['id'],rules.Approval(digest=out['activation_digests'][str(draft['id'])]),ctx,db)
    return draft

def sample():
    return [dict(date=str(START),session='morning',milk_type='cow',litres='100',fat='3.5',snf='8.5',rate='42',amount='4200')]

def test_pure_quantity_rates_deductions_and_no_mutation():
    lines=sample()
    ev=evaluate(lines,[Version('qty',1,START,spec('QUANTITY','1')),
                       Version('bonus',1,START,spec('RATE','1.5',payout='IMMEDIATE')),
                       Version('fee',1,START,spec('DEDUCTION','.25',basis='BILLABLE'))],end=END)
    assert ev.billable_litres==99 and D(ev.lines[0]['rate'])==D('43.5')
    assert D(ev.deductions['rule:qty']['amount'])==42
    assert D(ev.deductions['rule:fee']['amount'])==D('24.75')
    assert ev.rate_delta==150
    assert lines[0]['amount']=='4200' and 'billable_litres' not in lines[0]

def test_gross_base_and_deferred_are_not_double_paid():
    for basis,mode,rate,held in [('BASE','DEFERRED','42','150'),('BASE','IMMEDIATE','43.5','0'),
        ('GROSS','DEFERRED','40.5','150'),('GROSS','NONE','40.5','0'),('GROSS','IMMEDIATE','42','0')]:
        ev=evaluate(sample(),[Version('r',1,START,spec('RATE','1.5',chart_basis=basis,payout=mode))])
        assert D(ev.lines[0]['rate'])==D(rate)
        assert D(ev.deferred.get('rule:r',{}).get('amount','0'))==D(held)

def test_cap_carry_fixed_once_and_debt():
    lines=[dict(sample()[0],date='2026-12-21',litres='5',amount='210'),dict(sample()[0],date='2026-12-22',litres='5',amount='210')]
    versions=[Version('fee',1,START,spec('DEDUCTION','100',operator='FIXED',cap=100)),
              Version('fee',2,date(2026,12,22),spec('DEDUCTION','150',operator='FIXED',cap=100)),
              Version('debt',1,START,spec('RECOVERY','1',operator='FIXED'))]
    ev=evaluate(lines,versions,balances={'debt':{'debt':D(20)}})
    assert D(ev.deductions['rule:fee']['amount'])==100
    r=allocate(50,{k:v['amount'] for k,v in ev.deductions.items()},None,[],None,END,dynamic=ev.deductions)
    assert D(r['total_recovered'])==50
    assert D(r['total_outstanding'])==70  # debt + unpaid fee, not just instalment
    r2=allocate(100,{}, {'recovery':r},[],None,date(2027,1,10))
    assert D(r2['total_recovered'])==51

def test_sample_preview_selected_rules_and_owner_approval(fx,clock):
    db,ctx,f=fx
    q=add(db,ctx,spec('QUANTITY','1',name='लिटर घट'),approve=False)
    a=add(db,ctx,spec('ANAMAT','2',basis='BILLABLE',name='बचत'),approve=False)
    r=add(db,ctx,spec('RATE','1.5',payout='DEFERRED',name='बक्षीस'),approve=False)
    p=rules.owner_preview(rules.Preview(version_ids=[q['id'],a['id'],r['id']]),ctx,db)
    assert len(p['bill']['milk_lines'])==20
    assert D(p['original_amount'])==4200 and D(p['bill']['billable_litres'])==99
    assert D(p['bill']['payable'])==3960 and D(p['owner_reserve'])==150
    assert 'बक्षीस' not in str(p['bill'])
    assert D(p['bill']['bill_breakdown']['net_difference'])==0
    assert db.query(CustomerBill).count()==db.query(V3Notification).count()==db.query(DairyRuleAccountEvent).count()==0
    assert db.query(DairyRuleVersion).filter_by(status='ACTIVE').count()==0
    rules.activate(q['id'],rules.Approval(digest=p['activation_digests'][str(q['id'])]),ctx,db)
    with pytest.raises(HTTPException) as exc:
        rules.activate(a['id'],rules.Approval(digest=p['activation_digests'][str(a['id'])]),ctx,db)
    assert exc.value.status_code==409

def test_finalization_preserves_valuations_and_frozen_bill(fx,clock):
    db,ctx,f=fx
    q=add(db,ctx,spec('QUANTITY','1'))
    a=add(db,ctx,spec('ANAMAT','2',basis='BILLABLE'))
    fee=add(db,ctx,spec('DEDUCTION','.25',basis='BILLABLE'))
    reserve=add(db,ctx,spec('RATE','1.5',payout='DEFERRED'))
    v3(db,ctx,f,day=START,litres='100');db.commit()
    old=db.query(V3MilkValuation).one();assert old.amount==4100
    clock[0]=END
    p=bill_preview(ctx,START,END,db)['bills'][0]
    assert D(p['billable_litres'])==99 and D(p['anamat_amount'])==198
    assert D(p['payable'])==D('3836.25')
    assert old.amount==4100
    out=finalize_billing(FinalizeBillingIn(start=START,end=END),ctx,db)
    bill=db.query(CustomerBill).one()
    assert D(bill.payable)==D('3836.25') and old.amount==4100
    assert db.query(AnamatEntry).one().amount==198
    assert db.query(DairyRuleAccountEvent).filter_by(kind='RESERVE_HELD').one().amount==150
    assert finalize_billing(FinalizeBillingIn(start=START,end=END),ctx,db)['already_finalized']
    assert db.query(DairyRuleAccountEvent).count()==3
    frozen=bill.snapshot.copy()
    next_day=date(2027,1,1);clock[0]=next_day
    add(db,ctx,spec('DEDUCTION','3'),day=next_day,key=fee['rule_key'])
    db.refresh(bill);assert bill.snapshot==frozen

def test_scope_and_support(fx,clock):
    db,ctx,f=fx
    other=Dairy(name='other',dairy_code='other');db.add(other);db.flush()
    alien=Customer(dairy_id=other.id,code='1',name='Other');db.add(alien);db.commit()
    with pytest.raises(HTTPException):
        rules.owner_draft(rules.Draft(effective_from=START,definition=spec('DEDUCTION','1',farmer_ids=[alien.id])),ctx,db)
    with pytest.raises(HTTPException) as exc:rules.admin_config(ctx.dairy.id,SimpleNamespace(id=ctx.user.id),db)
    assert exc.value.status_code==403
    rules.grant(rules.Grant(days=7),ctx,db)
    assert rules.admin_config(ctx.dairy.id,SimpleNamespace(id=ctx.user.id),db)['farmers'][0]['name']==f.code
    rules.grant(rules.Grant(days=0),ctx,db)
    with pytest.raises(HTTPException):rules.admin_config(ctx.dairy.id,SimpleNamespace(id=ctx.user.id),db)

def test_group_payout_farmer_override_and_date(fx,clock):
    db,ctx,a=fx
    b=Customer(dairy_id=ctx.dairy.id,code='4',name='Immediate',payout_method='CASH')
    db.add(b);db.flush()
    g=rules.group_create(rules.Group(name='गाय २'),ctx,db)
    rules.assign(rules.Assignment(farmer_ids=[b.id],group_id=g['id'],effective_from=START),ctx,db)
    rule=add(db,ctx,spec('RATE','1.5',payout='DEFERRED',group_modes={g['id']:'IMMEDIATE'}))
    sample=rules.owner_preview(rules.Preview(version_ids=[rule['id']],farmer_id=b.id),ctx,db)
    assert D(sample['bill']['milk_amount'])==4350 and D(sample['owner_reserve'])==0
    rules.save_override(a.id,rules.Override(rule_key=rule['rule_key'],effective_from=TODAY,mode='OVERRIDE',amount=D(2),payout='IMMEDIATE'),ctx,db)
    for day in (START,TODAY):
        v3(db,ctx,a,day=day,litres='10')
        v3(db,ctx,b,day=day,litres='10')
    db.commit()
    result={r['customer_id']:r for r in bill_preview(ctx,START,TODAY,db)['bills']}
    assert [D(r['rate']) for r in result[a.id]['milk_lines']]==[D(41),D(43)]
    assert D(result[a.id]['custom_rule_deferred'][0]['amount'])==15
    assert [D(r['rate']) for r in result[b.id]['milk_lines']]==[D('42.5')]*2
    assert {D(r.rate_per_litre) for r in db.query(V3MilkValuation)}=={D(41)}

def test_reserve_release_follows_early_close_and_is_posted_once(fx,clock):
    db,ctx,f=fx
    r=add(db,ctx,spec('RATE','1.5',payout='DEFERRED'))
    v3(db,ctx,f,day=START,litres='100');db.commit()
    clock[0]=END
    finalize_billing(FinalizeBillingIn(start=START,end=END),ctx,db)
    assert db.query(DairyRuleAccountEvent).filter_by(kind='RESERVE_HELD').one().amount==150
    jan1=date(2027,1,1);jan3=date(2027,1,3);jan4=date(2027,1,4);jan10=date(2027,1,10)
    clock[0]=jan3
    body=rules.AccountChange(farmer_id=f.id,rule_key=r['rule_key'],amount=D(150),effective_from=jan1,request_id='release-01')
    rules.release(body,ctx,db)
    with pytest.raises(HTTPException):rules.release(body.model_copy(update={'amount':D(151)}),ctx,db)
    finalize_billing(FinalizeBillingIn(start=jan1,end=jan3,early_close=True),ctx,db)
    assert db.query(DairyRuleAccountEvent).filter_by(kind='RESERVE_RELEASED').count()==0
    clock[0]=jan10
    bill=bill_preview(ctx,jan4,jan10,db)['bills'][0]
    assert D(bill['payable'])==150
    finalize_billing(FinalizeBillingIn(start=jan4,end=jan10),ctx,db)
    assert db.query(DairyRuleAccountEvent).filter_by(kind='RESERVE_RELEASED').one().amount==150
    assert finalize_billing(FinalizeBillingIn(start=jan4,end=jan10),ctx,db)['already_finalized']

def test_configured_anamat_exemption_and_draft_discard(fx,clock):
    db,ctx,f=fx
    from app.models import FarmerAnamatRule
    db.add(FarmerAnamatRule(dairy_id=ctx.dairy.id,farmer_id=f.id,effective_from=START,per_litre=D(2)))
    db.commit()
    a=add(db,ctx,spec('ANAMAT','3'))
    rules.save_override(f.id,rules.Override(rule_key=a['rule_key'],mode='EXEMPT',effective_from=START),ctx,db)
    v3(db,ctx,f,day=START,litres='10');db.commit()
    assert D(bill_preview(ctx,START,TODAY,db)['bills'][0]['anamat_amount'])==0
    draft=add(db,ctx,spec('DEDUCTION','10',operator='FIXED'),approve=False)
    rules.discard(draft['id'],ctx,db)
    assert next(r for r in rules.owner_config(ctx,db)['rules'] if r['id']==draft['id'])['status']=='DISCARDED'
    with pytest.raises(HTTPException):rules.owner_preview(rules.Preview(version_ids=[draft['id']]),ctx,db)
