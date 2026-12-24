"""Effective-dated admin takeover leaves earlier milk and outstanding reserve intact."""
from datetime import timedelta
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.models import DairyBakshisRule, DairyRuleVersion, DairyRuleAccountEvent, FarmerAnamatRule, FarmerBakshisRule
from app.services.business_rules import RuleBook
from app.services.kapat import KapatSpec, check_custom_conflicts, interest_display, anamat_for_farmer
from app.services.kapat_migration import prepare_migration, apply_carry, apply_bonus_replacement, custom_compatibility
from app.services.kapat_preview import KapatPreview, kapat_preview
from app.services.bakshis import quote
from test_v490_kapat import dbx, version, DAY, OLD, END
from test_v492_kapat_rate_preview import add_rate
from test_v491_kapat_migration import add_farmer

def quoted(db,d,f,day):
    return quote(db,SimpleNamespace(dairy_id=d.id,farmer_id=f.id,collection_date=day,milk_type='cow'),D(42),D(10))

def test_takeover_preserves_actual_milk_reserve_and_future_revisions(dbx,monkeypatch):
    db,d,other,u,f=dbx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    positive=add_farmer(db,d,'2',bachat_per_litre=2)
    db.add(FarmerAnamatRule(dairy_id=d.id,farmer_id=f.id,effective_from=OLD,per_litre=0))
    db.add(FarmerBakshisRule(dairy_id=d.id,farmer_id=positive.id,effective_from=OLD,mode='NONE'))
    old=add_rate(db,d,u,payout='DEFERRED')
    db.add(DairyRuleVersion(dairy_id=d.id,rule_key='bonus',revision=2,effective_from=END,status='ACTIVE',
        definition=old.model_copy(update={'amount':D(3)}).model_dump(mode='json'),created_by=u.id,approved_by=u.id))
    db.add(DairyRuleAccountEvent(dairy_id=d.id,farmer_id=f.id,rule_key='bonus',
        event_date=OLD,kind='RESERVE_HELD',amount=150,reference='old-reserve'))
    db.flush()
    spec=KapatSpec(enabled=['anamat','bonus','interest'],bonus_rate='1.5',interest_rate=12)
    with pytest.raises(HTTPException):kapat_preview(db,d.id,KapatPreview(definition=spec))
    before=quoted(db,d,positive,OLD)
    review,carry,retire=kapat_preview(db,d.id,KapatPreview(definition=spec,replace_bonus_keys=['bonus']),include_plan=True)
    assert review['effective_from']==str(DAY)
    assert [D(s['rate']) for s in review['samples']]==[D('43.5'),D(42)]
    assert [D(s['reserve']) for s in review['samples']]==[D(0),D(150)]
    assert len(retire)==2 and db.query(DairyRuleVersion).count()==2
    canonical=KapatSpec.model_validate(review['definition'])
    version(db,d,u,canonical)
    apply_carry(db,d.id,carry);apply_bonus_replacement(db,d.id,u.id,retire);db.flush()
    assert quoted(db,d,positive,OLD)==before
    for day in [DAY,END]:
        assert quoted(db,d,f,day)[0]==D('43.5')
        rate,amount,meta=quoted(db,d,positive,day)
        assert rate==D('43.5') and meta['bakshis_withheld']==D(15)
        book=RuleBook(db,d.id,day,day)
        assert book.balances[f.id]['bonus']['reserve']==150
        assert not any(v.spec.enabled for v in [max((v for v in book.versions if v.key=='bonus'),key=lambda v:(v.effective,v.revision))])
    assert custom_compatibility(db,d.id,DAY)=={}
    check_custom_conflicts(db,d.id,canonical,DAY)
    assert db.query(DairyRuleAccountEvent).count()==1
    assert interest_display(db,d.id,DAY)=={'rate':'12','basis':'ANNUAL','enabled':True}
    with pytest.raises(HTTPException):kapat_preview(db,other.id,KapatPreview(definition=spec,replace_bonus_keys=['bonus']))

def test_owner_values_are_not_overwritten_and_new_farmer_starts_at_zero(dbx):
    db,d,other,u,f=dbx
    version(db,d,u,KapatSpec(enabled=['anamat'],anamat_rate=2),OLD)
    zero=add_farmer(db,d,'2',bachat_per_litre=3)
    db.add(FarmerAnamatRule(dairy_id=d.id,farmer_id=zero.id,effective_from=OLD,per_litre=0))
    db.flush()
    spec,plan,_=prepare_migration(db,d.id,DAY,KapatSpec(enabled=['anamat','bonus'],anamat_rate=50,bonus_rate='1.5'))
    assert spec.anamat_rate==0
    version(db,d,u,spec);apply_carry(db,d.id,plan);db.flush()
    assert anamat_for_farmer(db,d.id,f.id,DAY,spec)==2
    assert anamat_for_farmer(db,d.id,zero.id,DAY,spec)==0
    newcomer=add_farmer(db,d,'3')
    assert anamat_for_farmer(db,d.id,newcomer.id,DAY,spec)==0

def test_legacy_scheduled_rate_replacement_requires_review(dbx,monkeypatch):
    db,d,other,u,f=dbx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    db.add(DairyBakshisRule(dairy_id=d.id,effective_from=END,per_litre=2,chart_basis='BASE'))
    db.flush()
    spec=KapatSpec(enabled=['bonus'],bonus_rate='1.5')
    with pytest.raises(HTTPException):kapat_preview(db,d.id,KapatPreview(definition=spec))
    review=kapat_preview(db,d.id,KapatPreview(definition=spec,replace_legacy_bonus=True))
    version(db,d,u,KapatSpec.model_validate(review['definition']))
    assert quoted(db,d,f,END)[0]==D('43.5')
    assert db.query(DairyBakshisRule).count()==1

def test_owner_legacy_bonus_switch_keeps_current_preference_and_uses_anamat_next_term(dbx,monkeypatch):
    db,d,other,u,f=dbx
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    positive=add_farmer(db,d,'2',bachat_per_litre=2)
    db.add_all([DairyBakshisRule(dairy_id=d.id,effective_from=OLD,per_litre='1.5',chart_basis='BASE'),
                FarmerBakshisRule(dairy_id=d.id,farmer_id=positive.id,effective_from=OLD,mode='NONE')])
    db.flush()
    before=quoted(db,d,positive,OLD)
    review,carry,retire=kapat_preview(db,d.id,KapatPreview(definition=KapatSpec(enabled=['anamat','bonus'],bonus_rate='1.5')),include_plan=True)
    assert not retire
    version(db,d,u,KapatSpec.model_validate(review['definition']))
    apply_carry(db,d.id,carry);db.flush()
    assert quoted(db,d,positive,OLD)==before
    assert quoted(db,d,positive,DAY)[2]['bakshis_withheld']==15
    assert quoted(db,d,f,DAY)[0]==D('43.5')
    assert db.query(FarmerBakshisRule).count()==1
