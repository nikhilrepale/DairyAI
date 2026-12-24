from datetime import date,timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException

from test_v490_kapat import dbx, version, DAY, OLD, END
from app.models import (Customer, FarmerMasterProfile, FarmerAnamatRule, FarmerBakshisRule,
    DairyFinancialPolicy, DairyBakshisRule, DairyKapatFarmerCarry, DairyKapatVersion,
    FarmerMilkDifference, FarmerLitreGhasara, DairyRuleVersion, Advance, LedgerEntry)
from app.services.kapat import KapatSpec, at, anamat_for_farmer
from app.services.kapat_migration import prepare_migration, suggested_definition, apply_carry
from app.services.kapat_preview import kapat_preview, KapatPreview
from app.services.settlements import SettlementService
from app.services.bakshis import quote
from app.services.finance_v39 import TermAdjustments
from app.services.business_rules import RuleSpec


def add_farmer(db,d,code,**profile):
    f=Customer(dairy_id=d.id,code=code,name=code)
    db.add(f);db.flush()
    if profile:
        db.add(FarmerMasterProfile(dairy_id=d.id,farmer_id=f.id,**profile))
        db.flush()
    return f


def line(day=OLD,kind='cow'):
    return dict(date=str(day),milk_type=kind,litres='100',amount='4200',scan_row_id=None)


def anamat(db,d,f,day=OLD,kind='cow'):
    profile=db.query(FarmerMasterProfile).filter_by(dairy_id=d.id,farmer_id=f.id).first()
    return SettlementService(db,d.id)._anamat_for_lines(profile,[line(day,kind)],f.id)[0]


def milk(db,d,f,day=OLD):
    return quote(db,SimpleNamespace(dairy_id=d.id,farmer_id=f.id,collection_date=day,milk_type='cow'),D(42),D(10))


def test_carry_preserves_explicit_zero_inherited_zero_and_profile_fallback(dbx):
    db,d,other,u,f=dbx
    positive=add_farmer(db,d,'2',bachat_per_litre=2)
    zero=add_farmer(db,d,'3',bachat_per_litre=2)
    scheduled=add_farmer(db,d,'4',bachat_per_litre=0)
    db.add_all([FarmerAnamatRule(dairy_id=d.id,farmer_id=zero.id,effective_from=OLD,per_litre=0),
                FarmerAnamatRule(dairy_id=d.id,farmer_id=scheduled.id,effective_from=END,per_litre=3)])
    db.flush()
    initial=[anamat(db,d,x) for x in (f,positive,zero,scheduled)]
    assert initial==[0,200,0,0]
    spec,plan,summary=prepare_migration(db,d.id,DAY,KapatSpec(enabled=['anamat'],anamat_rate=2))
    assert summary['farmers']==4 and summary['counts']['anamat_zero']==3
    assert db.query(DairyKapatFarmerCarry).count()==0
    version(db,d,u,spec);apply_carry(db,d.id,plan);db.flush()
    assert [anamat(db,d,x) for x in (f,positive,zero,scheduled)]==initial
    assert [anamat(db,d,x,DAY) for x in (f,positive,zero,scheduled)]==initial
    assert anamat(db,d,scheduled,END)==300
    assert db.query(FarmerAnamatRule).count()==2
    newcomer=add_farmer(db,d,'5')
    assert anamat(db,d,newcomer,DAY)==200
    assert at(db,other.id,DAY) is None
    assert prepare_migration(db,d.id,DAY,spec)[1]==[]


def test_species_specific_inheritance_and_future_profile_are_preserved(dbx):
    db,d,other,u,f=dbx
    future=add_farmer(db,d,'2',bachat_per_litre=4,financial_effective_from=END)
    db.add(DairyFinancialPolicy(dairy_id=d.id,version=1,effective_from=OLD,anamat_enabled=True,
        anamat_rate=2,anamat_cow_rate='1.25',anamat_buffalo_rate='2.75',created_by=u.id))
    db.flush()
    spec,plan,_=prepare_migration(db,d.id,DAY,KapatSpec(enabled=['anamat','bonus'],anamat_rate=5,bonus_mode='AUTO_ANAMAT',bonus_rate='1.5'))
    version(db,d,u,spec);apply_carry(db,d.id,plan);db.flush()
    assert anamat(db,d,f,OLD,'cow')==125
    assert anamat(db,d,f,DAY,'cow')==125 and anamat(db,d,f,DAY,'buffalo')==275
    assert anamat(db,d,future,DAY,'buffalo')==275 and anamat(db,d,future,END)==400
    assert anamat_for_farmer(db,d.id,f.id,DAY,spec,milk_type='buffalo')==D('2.75')


def test_manual_bonus_modes_preserved_with_legacy_kapati(dbx):
    db,d,other,u,f=dbx
    immediate=add_farmer(db,d,'2')
    none=add_farmer(db,d,'3')
    db.add_all([DairyBakshisRule(dairy_id=d.id,effective_from=OLD,per_litre='1.5',chart_basis='BASE'),
        FarmerBakshisRule(dairy_id=d.id,farmer_id=f.id,effective_from=OLD,mode='DEFERRED'),
        FarmerBakshisRule(dairy_id=d.id,farmer_id=immediate.id,effective_from=OLD,mode='IMMEDIATE'),
        FarmerMilkDifference(dairy_id=d.id,customer_id=f.id,effective_from=OLD,per_litre='-.25',note='',created_by=u.id),
        FarmerLitreGhasara(dairy_id=d.id,customer_id=f.id,effective_from=OLD,base_litres=100,deduction_litres=1,created_by=u.id)])
    db.flush()
    old=[milk(db,d,x) for x in (f,immediate,none)]
    spec=suggested_definition(db,d.id,DAY)
    assert spec.bonus_mode=='MANUAL' and spec.bonus_rate==D('1.5')
    spec,plan,summary=prepare_migration(db,d.id,DAY,spec)
    assert summary['bonus_before']==summary['bonus_after']=={'IMMEDIATE':1,'DEFERRED':1,'NONE':1}
    version(db,d,u,spec);apply_carry(db,d.id,plan);db.flush()
    assert [milk(db,d,x,DAY) for x in (f,immediate,none)]==old
    assert [milk(db,d,x,OLD) for x in (f,immediate,none)]==old
    for day in (OLD,DAY):
        adj=TermAdjustments(db,d.id,day,day)
        assert adj.difference(f.id,[line(day)])[0]==D('-25')
        assert adj.ghasara(f.id,[line(day)])[:2]==(D('1'),D('42'))
    assert db.query(LedgerEntry).count()==0


def test_existing_custom_bonus_keeps_legacy_valuation_and_configured_rule(dbx):
    db,d,other,u,f=dbx
    db.add_all([DairyBakshisRule(dairy_id=d.id,effective_from=OLD,per_litre='1.5',chart_basis='BASE'),
                FarmerBakshisRule(dairy_id=d.id,farmer_id=f.id,effective_from=OLD,mode='DEFERRED')])
    rule=RuleSpec(name='Existing custom bonus',kind='RATE',amount='0.5',operator='PER_LITRE')
    custom=DairyRuleVersion(dairy_id=d.id,rule_key='existing-bonus',revision=1,effective_from=OLD,status='ACTIVE',
        definition=rule.model_dump(mode='json'),created_by=u.id,approved_by=u.id)
    db.add(custom);db.flush()
    old=milk(db,d,f)
    spec=suggested_definition(db,d.id,DAY)
    assert not spec.has('bonus') and 'bonus' in spec.legacy_passthrough
    spec,plan,summary=prepare_migration(db,d.id,DAY,spec)
    assert summary['custom_compatibility']['bonus']==['Existing custom bonus']
    version(db,d,u,spec);apply_carry(db,d.id,plan);db.flush()
    assert milk(db,d,f,DAY)==old
    assert db.query(DairyRuleVersion).one().definition==rule.model_dump(mode='json')


def test_preview_digest_invalidates_on_farmer_change_and_is_read_only(dbx,monkeypatch):
    db,d,other,u,f=dbx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    spec=KapatSpec(enabled=['anamat','bonus'],anamat_rate=2,bonus_rate='1.5',bonus_mode='AUTO_ANAMAT')
    body=KapatPreview(definition=spec)
    first=kapat_preview(db,d.id,body)
    assert first['migration']['bonus_after']['IMMEDIATE']==1
    assert first['migration']['counts']['bonus_changed']==1
    db.add(FarmerBakshisRule(dairy_id=d.id,farmer_id=f.id,effective_from=OLD,mode='IMMEDIATE'));db.flush()
    second=kapat_preview(db,d.id,body)
    assert first['digest']!=second['digest']
    assert db.query(DairyKapatFarmerCarry).count()==db.query(DairyKapatVersion).count()==0


def test_pending_future_dairy_policy_blocks_cutover(dbx):
    db,d,other,u,f=dbx
    db.add(DairyBakshisRule(dairy_id=d.id,effective_from=DAY+timedelta(days=10),per_litre=2,chart_basis='BASE'));db.flush()
    with pytest.raises(HTTPException) as err:prepare_migration(db,d.id,DAY,KapatSpec(enabled=['bonus']))
    assert err.value.status_code==409
