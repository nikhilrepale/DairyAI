"""Existing configurable RATE rules are included in the non-posting admin demo."""
from decimal import Decimal as D
from datetime import timedelta
import pytest
from fastapi import HTTPException
from app.models import Customer, DairyRuleVersion, DairyRuleOverride, DairyKapatVersion, LedgerEntry, DairyKapatFarmerCarry, DairyRuleAccountEvent, FarmerAnamatRule
from app.services.business_rules import RuleSpec
from app.services.kapat import KapatSpec
from app.services.kapat_migration import suggested_definition
from app.services.kapat_preview import KapatPreview, kapat_preview
from test_v490_kapat import dbx, DAY, OLD


def add_rate(db,d,u,**kwargs):
    spec=RuleSpec.model_validate(dict(name='बक्षीस',kind='RATE',operator='PER_LITRE',amount='1.5',**kwargs))
    db.add(DairyRuleVersion(dairy_id=d.id,rule_key='bonus',revision=1,effective_from=OLD,status='ACTIVE',
        definition=spec.model_dump(mode='json'),created_by=u.id,approved_by=u.id))
    db.flush()
    return spec


def preview(db,d,monkeypatch,**kwargs):
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:OLD)
    return kapat_preview(db,d.id,KapatPreview(definition=suggested_definition(db,d.id,DAY),**kwargs))


def test_existing_bonus_variants_show_exact_rate_and_reserve(dbx,monkeypatch):
    db,d,other,u,f=dbx
    add_rate(db,d,u,variants={'regular':{'name':'गाय २','payout':'IMMEDIATE'},
        'diwali':{'name':'गाय १','payout':'DEFERRED'}},default_variant='regular')
    out=preview(db,d,monkeypatch)
    assert out['effective_from']==str(DAY)
    regular,diwali=out['samples']
    assert [D(x['rate']) for x in out['samples']]==[D('43.5'),D(42)]
    assert [D(x['reserve']) for x in out['samples']]==[D(0),D(150)]
    assert D(regular['milk'])==4350 and D(diwali['milk'])==4200
    assert {D(r['rate']) for r in regular['bill']['milk_lines']}=={D('43.5')}
    assert {D(r['rate']) for r in diwali['bill']['milk_lines']}=={D(42)}
    assert 'बाकी' not in str(diwali['bill'].get('bakshis_withheld',''))
    assert not set(out['definition']['enabled']) & {'bonus'}
    for model in (LedgerEntry,DairyKapatVersion,DairyKapatFarmerCarry,DairyRuleAccountEvent):
        assert db.query(model).count()==0
    assert db.query(DairyRuleVersion).count()==1


def test_selected_farmer_respects_scope_and_variant(dbx,monkeypatch):
    db,d,other,u,f=dbx
    add_rate(db,d,u,farmer_ids=[f.id],assignment_required=True,variants={'regular':{'name':'गाय २','payout':'IMMEDIATE'},
        'diwali':{'name':'गाय १','payout':'DEFERRED'}})
    db.add(DairyRuleOverride(dairy_id=d.id,farmer_id=f.id,rule_key='bonus',effective_from=OLD,
        settings={'mode':'OVERRIDE','variant_key':'regular'}))
    db.flush()
    first=preview(db,d,monkeypatch,sample_farmer_id=f.id)
    assert D(first['samples'][0]['rate'])==42
    actual=first['samples'][-1]
    assert D(actual['rate'])==D('43.5')
    assert actual['farmer_id']==f.id
    db.query(DairyRuleOverride).one().settings={'mode':'OVERRIDE','variant_key':'diwali'}
    db.flush()
    updated=preview(db,d,monkeypatch,sample_farmer_id=f.id)
    assert D(updated['samples'][-1]['rate'])==42
    assert D(updated['samples'][-1]['reserve'])==150
    assert first['digest']!=updated['digest']
    stranger=Customer(dairy_id=other.id,code='2',name='Other')
    db.add(stranger);db.flush()
    with pytest.raises(HTTPException):preview(db,d,monkeypatch,sample_farmer_id=stranger.id)


def test_rate_already_in_chart_and_shift(dbx,monkeypatch):
    db,d,other,u,f=dbx
    add_rate(db,d,u,chart_basis='GROSS',shift='evening',variants={'regular':{'name':'regular','payout':'IMMEDIATE'},
        'diwali':{'name':'diwali','payout':'DEFERRED'}},default_variant='regular')
    morning=preview(db,d,monkeypatch,sample_rate='43.5')
    evening=preview(db,d,monkeypatch,sample_rate='43.5',sample_shift='evening')
    assert [D(x['rate']) for x in morning['samples']]==[D('43.5')]*2
    assert [D(x['rate']) for x in evening['samples']]==[D('43.5'),D(42)]
    assert D(evening['samples'][1]['reserve'])==150


def test_future_effective_rate_is_not_backdated(dbx,monkeypatch):
    db,d,other,u,f=dbx
    add_rate(db,d,u)
    row=db.query(DairyRuleVersion).one()
    row.effective_from=DAY+timedelta(days=5);db.flush()
    result=preview(db,d,monkeypatch)
    assert [D(x) for x in result['samples'][0]['rates']]==[D(42),D('43.5')]
    assert D(result['samples'][0]['milk'])==4275
    assert row.effective_from==DAY+timedelta(days=5)


def test_current_approved_rate_review_is_independent_of_proposed_setup(dbx,monkeypatch):
    from app.services.kapat_preview import current_rate_review
    from app.services.settlements import SettlementService
    db,d,other,u,f=dbx
    def existing(self,customer,start,end):
        assert customer.id==f.id
        return {'phone':'private','name':'private','milk_lines':[
            dict(date=str(OLD),session='morning',milk_type='cow',litres='10',fat='3.5',snf='8.5',
                 rate='43.5',amount='435',bakshis_withheld='0'),
            dict(date=str(OLD),session='evening',milk_type='cow',litres='10',fat='3.5',snf='8.5',
                 rate='43.5',amount='435',bakshis_withheld='15',bakshis_rate='1.5')],
            'bakshis_withheld':'15','custom_rule_deferred':[]}
    monkeypatch.setattr(SettlementService,'customer_preview',existing)
    actual=current_rate_review(db,d.id,f.id,OLD,OLD)
    assert [D(x['rate']) for x in actual['rows']]==[D('43.5'),D(42)]
    assert D(actual['reserve'])==15
    assert 'phone' not in actual and 'name' not in actual
    assert db.query(LedgerEntry).count()==0
    with pytest.raises(HTTPException):current_rate_review(db,other.id,f.id,OLD,OLD)


def test_current_rate_review_reads_real_approved_milk_and_custom_rate(dbx):
    from app.services.kapat_preview import current_rate_review
    from app.services.rate_charts import RateChartService
    from app.models import ScanBatch, ScanRow
    db,d,other,u,f=dbx
    svc=RateChartService(db,d.id,u.id)
    chart=svc.create_draft(dict(name='Cow',milk_type='cow',purpose='PURCHASE',chart_type='FIXED_RATE',
        effective_from=OLD,fixed_rate=D(42),entries=[]))
    svc.activate(chart.id)
    add_rate(db,d,u)
    batch=ScanBatch(dairy_id=d.id,kind='milk');db.add(batch);db.flush()
    for shift,approved in [('morning',True),('evening',False)]:
        db.add(ScanRow(dairy_id=d.id,batch_id=batch.id,customer_id=f.id,approved=approved,
            collection_date=OLD,session=shift,milk_type='cow',quantity=10,fat=3.5,snf=8.5,
            rate_chart_id=chart.id,rate_per_litre=D(42),calculated_amount=D(420),amount=D(420)))
    db.flush()
    result=current_rate_review(db,d.id,f.id,OLD,OLD)
    assert len(result['rows'])==1
    row=result['rows'][0]
    assert D(row['chart_rate'])==42 and D(row['rate'])==D('43.5') and D(row['difference'])==D('1.5')
    assert db.query(ScanRow).filter_by(approved=True).one().rate_per_litre==42
    assert db.query(LedgerEntry).count()==0
