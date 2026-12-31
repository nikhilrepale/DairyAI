"""Account access, billing cadence and two-party rule approval."""
from datetime import date
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.models import DairyRuleAccess, DairyKapatVersion, User, DairyMembership
from app.services.settlements import term_for
from app.services.billing_segments import open_segment
from app.services.kapat import KapatSpec, pending, at
from test_v513_feed_accounts import fx513


def test_tenant_calendar_and_existing_dairy(fx513):
    db=fx513
    db.add(DairyRuleAccess(dairy_id=1,onboarding={'ready':True,'billing_cycle':'HALF_MONTH'}))
    db.flush()
    day=date(2028,2,29)
    assert term_for(day,db,1)==(date(2028,2,16),day)
    assert term_for(day,db,2)==(date(2028,2,21),day)
    assert open_segment(db,1,day)==(date(2028,2,16),day)
    assert term_for(date(2027,2,14),cycle='HALF_MONTH')==(date(2027,2,1),date(2027,2,15))
    assert term_for(date(2027,2,28),cycle='MONTHLY')==(date(2027,2,1),date(2027,2,28))
    assert term_for(date(2027,12,31),cycle='TEN_DAY')==(date(2027,12,21),date(2027,12,31))


def test_bonus_not_coupled_to_anamat_for_all_deferred():
    sp=KapatSpec(enabled=['bonus'],bonus_rate='1.5',bonus_mode='ALL_DEFERRED')
    assert sp.bonus_choice(0)==sp.bonus_choice(1.5)=='DEFERRED'
    old=sp.model_copy(update={'bonus_mode':'AUTO_ANAMAT'})
    assert old.bonus_choice(0)=='IMMEDIATE' and old.bonus_choice(1.5)=='DEFERRED'


def test_initial_approval_without_chart_then_owner_decision(fx513,monkeypatch):
    from app.routes.business_rules import KapatApproval, RuleDecision, admin_kapat_preview, publish_kapat, decide_kapat
    from app.services.kapat_preview import KapatPreview
    from app.services import platform_remittance
    monkeypatch.setattr(platform_remittance,'india_today',lambda:date(2026,12,29))
    db=fx513
    admin=User(name='Admin',password_hash='test')
    owner=User(name='Owner',password_hash='test')
    db.add_all([admin,owner,DairyRuleAccess(dairy_id=1,onboarding={'ready':False,'billing_cycle':'HALF_MONTH'})]);db.flush()
    db.add(DairyMembership(dairy_id=1,user_id=owner.id,role='OWNER'))
    db.commit()
    def review(spec,initial=False):
        body=KapatPreview(definition=spec)
        preview=admin_kapat_preview(1,body,admin,db)
        return KapatApproval(**body.model_dump(),digest=preview['digest'],approval_note='Reviewed fixture',owner_confirmed=False,setup_confirmed=initial,migration_changes_confirmed=True)
    initial=publish_kapat(1,review(KapatSpec(),True),admin,db)
    assert initial['pending'] is False and not pending(db,1)
    assert initial['onboarding']['billing_cycle']=='HALF_MONTH'
    assert initial['onboarding']['chart_id'] is None
    assert db.query(DairyKapatVersion).count()==1
    spec=KapatSpec(enabled=['bonus'],bonus_mode='ALL_DEFERRED',bonus_rate='1.5')
    proposal=publish_kapat(1,review(spec),admin,db)['proposal']
    assert proposal and db.query(DairyKapatVersion).count()==1
    assert not at(db,1,date(2026,12,29)).enabled
    ctx=SimpleNamespace(dairy=SimpleNamespace(id=1),user=owner,platform_actor=admin.id)
    with pytest.raises(HTTPException) as denied:
        decide_kapat(RuleDecision(proposal_id=proposal['id'],accept=True),ctx,db)
    assert denied.value.status_code==403
    ctx.platform_actor=None
    with pytest.raises(HTTPException) as stale:
        decide_kapat(RuleDecision(proposal_id='wrong',accept=True),ctx,db)
    assert stale.value.status_code==409
    rejected=decide_kapat(RuleDecision(proposal_id=proposal['id'],accept=False),ctx,db)
    assert not rejected['proposal'] and db.query(DairyKapatVersion).count()==1
    proposal=publish_kapat(1,review(spec),admin,db)['proposal']
    approved=decide_kapat(RuleDecision(proposal_id=proposal['id'],accept=True),ctx,db)
    assert not approved['proposal'] and db.query(DairyKapatVersion).count()==2
    assert not at(db,1,date(2026,12,29)).enabled
    assert at(db,1,date(2027,1,1)).bonus_mode=='ALL_DEFERRED'


def test_initial_demo_without_actual_chart_is_nonposting(fx513,monkeypatch):
    from app.services.kapat_preview import KapatPreview, kapat_preview
    from app.services import platform_remittance
    from app.models import BillingPeriod, LedgerEntry
    monkeypatch.setattr(platform_remittance,'india_today',lambda:date(2026,12,29))
    db=fx513
    db.add(DairyRuleAccess(dairy_id=1,onboarding={'ready':False,'billing_cycle':'MONTHLY'}))
    db.flush()
    plain=kapat_preview(db,1,KapatPreview(definition=KapatSpec()))
    assert plain['effective_from']=='2026-12-01'
    assert all(float(x['payable'])==4200 for x in plain['samples'])
    deferred=kapat_preview(db,1,KapatPreview(definition=KapatSpec(enabled=['bonus'],bonus_rate='1.5',bonus_mode='ALL_DEFERRED')))
    assert all(float(x['reserve'])==150 for x in deferred['samples'])
    assert all(float(x['payable'])==4200 for x in deferred['samples'])
    assert db.query(DairyKapatVersion).count()==db.query(BillingPeriod).count()==db.query(LedgerEntry).count()==0


def test_referral_reward_remains_monthly_with_new_calendars():
    from decimal import Decimal
    from app.services.referrals import discounted_fee
    base=Decimal('300');effective=date(2027,1,1)
    for cycle,ranges in [
        ('TEN_DAY',[(1,10),(11,20),(21,31)]),
        ('HALF_MONTH',[(1,15),(16,31)]),
        ('MONTHLY',[(1,31)]),
    ]:
        assert sum(base-discounted_fee(base,effective,date(2027,1,a),date(2027,1,b),cycle) for a,b in ranges)==Decimal('100')
    assert discounted_fee(base,effective,date(2027,1,2),date(2027,1,31),'MONTHLY')==base
