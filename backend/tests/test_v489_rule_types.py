"""Rule-specific types, quantity overrides, and display-only preferences."""
from datetime import date
from decimal import Decimal as D
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, User, Customer, DairyRuleAccess, DairyRuleOverride, DairyRuleVersion
from app.services.business_rules import RuleSpec, Version, evaluate
from app.services.rule_workspace import directory, preferences

START=date(2026,12,21)

def milk(day=START,litres='100'):
    return dict(date=str(day),session='morning',milk_type='cow',litres=litres,
                fat='3.5',snf='8.5',rate='42',amount=str(D(litres)*42))

def rule(kind,amount,**kw):
    return RuleSpec(name=kw.pop('name',kind),kind=kind,
                    operator='RATIO' if kind=='QUANTITY' else 'PER_LITRE',
                    amount=amount,**kw)

def calc(spec,o=None,group=None):
    return evaluate([milk()],[Version('r',1,START,spec)],group_at=lambda _:group,
                    override_at=lambda *_:o)

def test_opt_in_has_no_effect_until_farmer_is_assigned():
    s=rule('QUANTITY','1',assignment_required=True)
    assert calc(s).billable_litres==100
    ev=calc(s,{'mode':'OVERRIDE'})
    assert ev.billable_litres==99 and D(ev.deductions['rule:r']['amount'])==42
    ev=calc(s,{'mode':'OVERRIDE','amount':'2','base_litres':'50'})
    assert ev.billable_litres==96 and D(ev.deductions['rule:r']['amount'])==168
    assert calc(s,{'mode':'EXEMPT'}).billable_litres==100

def test_bakshis_categories_independent_from_milk_species():
    s=rule('RATE','1.5',variants={'r':{'name':'Regular','payout':'IMMEDIATE'},
        'd':{'name':'Diwali','payout':'DEFERRED'},'n':{'name':'Base','payout':'NONE'}},default_variant='r')
    assert D(calc(s).lines[0]['rate'])==D('43.5')
    ev=calc(s,{'mode':'OVERRIDE','variant_key':'d'})
    assert D(ev.lines[0]['rate'])==42 and D(ev.deferred['rule:r']['amount'])==150
    assert not ev.deductions
    ev=calc(s,{'mode':'OVERRIDE','variant_key':'n'})
    assert D(ev.lines[0]['rate'])==42 and not ev.deferred
    gross=s.model_copy(update={'chart_basis':'GROSS'})
    assert D(calc(gross,{'mode':'OVERRIDE','variant_key':'d'}).lines[0]['rate'])==D('40.5')
    assert D(calc(gross,{'mode':'OVERRIDE','variant_key':'n'}).lines[0]['rate'])==D('40.5')

def test_rule_local_types_and_effective_quantity_buckets():
    q=rule('QUANTITY','1',variants={'a':{'name':'A','base_litres':'100'},
        'b':{'name':'B','base_litres':'50'}},default_variant='a')
    a=rule('ANAMAT','2',assignment_required=True)
    second=date(2026,12,22)
    def override(key,day):
        if key=='q':return {'mode':'OVERRIDE','variant_key':'b' if day==second else 'a'}
        return {'mode':'OVERRIDE','amount':'3'}
    ev=evaluate([milk(),milk(second)],[Version('q',1,START,q),Version('anamat',1,START,a)],override_at=override)
    assert ev.billable_litres==197
    assert D(ev.deductions['rule:q']['amount'])==126
    assert {D(v['rate']) for v in ev.anamat.values()}=={D(3)}

def test_selected_anamat_does_not_erase_legacy_on_opt_out():
    assert not calc(rule('ANAMAT','2',assignment_required=True),{'mode':'EXEMPT'}).anamat
    assert calc(rule('ANAMAT','2'),{'mode':'EXEMPT'}).anamat[0]['rate']=='0'

def test_legacy_scope_and_group_behavior_unchanged():
    s=rule('RATE','1.5',group_modes={2:'DEFERRED'})
    assert D(calc(s,group=2).deferred['rule:r']['amount'])==150
    assert D(calc(s,{'mode':'OVERRIDE','amount':'2','payout':'IMMEDIATE'},2).lines[0]['rate'])==44
    restricted=rule('QUANTITY','1',farmer_ids=[8],assignment_required=True)
    assert calc(restricted,{'mode':'OVERRIDE'}).billable_litres==100

def test_invalid_variants_are_rejected():
    with pytest.raises(ValueError):rule('QUANTITY','1',variants={'x':{'name':'X','amount':101}},default_variant='x')
    with pytest.raises(ValueError):rule('DEDUCTION','1',variants={'x':{'name':'X','payout':'DEFERRED'}},default_variant='x')
    with pytest.raises(ValueError):rule('RATE','1.5',variants={'x':{'name':'X'}})
    with pytest.raises(ValueError):rule('RATE','1.5',assignment_required=True,allow_override=False)
    with pytest.raises(ValueError):calc(rule('RATE','1.5',variants={'x':{'name':'X'}},default_variant='x'),{'mode':'OVERRIDE','variant_key':'missing'})

def test_directory_projection_is_tenant_scoped_and_never_changes_billing():
    engine=create_engine('sqlite://')
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        d=Dairy(dairy_code='a',name='A');other=Dairy(dairy_code='b',name='B');u=User(name='Owner',password_hash='x')
        db.add_all([d,other,u]);db.flush()
        a=Customer(dairy_id=d.id,code='1',name='A');b=Customer(dairy_id=other.id,code='1',name='B')
        db.add_all([a,b]);db.flush()
        s=rule('RATE','1.5',variants={'d':{'name':'Diwali','payout':'DEFERRED'}},assignment_required=True)
        db.add(DairyRuleVersion(dairy_id=d.id,rule_key='custom-bonus',revision=1,status='ACTIVE',effective_from=START,definition=s.model_dump(mode='json'),created_by=u.id))
        db.add(DairyRuleOverride(dairy_id=d.id,farmer_id=a.id,rule_key='custom-bonus',effective_from=START,settings={'mode':'OVERRIDE','variant_key':'d'}))
        db.add(DairyRuleAccess(dairy_id=d.id,ui_settings={'basic':['anamat'],'mobile':['custom-bonus','anamat']}));db.commit()
        items=[dict(id=a.id,bachat_per_litre='2',difference_per_litre='0',term_interest_rate=None,bakshis_mode='NONE',center_id=None)]
        columns=directory(db,d.id,START,items)
        assert {c['key'] for c in columns}=={'anamat','difference','interest','bonus','quantity','advance','digital','custom-bonus'}
        assert {c['key'] for c in columns if c['mobile']}=={'anamat','difference','interest'}
        assert 'Diwali' in items[0]['rule_values']['custom-bonus'] and '1.5' in items[0]['rule_values']['custom-bonus']
        assert 'custom-bonus' not in [c['key'] for c in directory(db,other.id,START,[])]
        assert preferences(db,other.id)['basic']!=['anamat']
        assert db.query(DairyRuleOverride).count()==1
    engine.dispose()
