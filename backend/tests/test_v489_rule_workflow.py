"""Authenticated owner route integration (run in the normal backend environment)."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace
import pytest
from fastapi import HTTPException
from app.models import Customer, DairyRuleOverride, CustomerBill, V3Notification
from app.routes import business_rules as rules
from app.routes.centers import owner_create_farmer, OwnerFarmerCreate, update_complete_farmer, OwnerFarmerCompleteEdit
from app.routes.experience import bill_preview
from test_v488_business_rules import fx, clock, add, approve_rule, spec, START, TODAY, END, v3


def test_owner_type_selection_preview_and_real_bill(fx,clock):
    db,ctx,a=fx
    ctx.membership=SimpleNamespace(role='OWNER')
    b=Customer(dairy_id=ctx.dairy.id,code='4',name='Later',payout_method='CASH')
    db.add(b);db.flush()
    r=add(db,ctx,spec('RATE','1.5',assignment_required=True,variants={
        'now':{'name':'Shetkari1','payout':'IMMEDIATE'},'later':{'name':'Shetkari2','payout':'DEFERRED'}}),approve=False)
    preview=rules.owner_preview(rules.Preview(version_ids=[r['id']],variant_keys={r['rule_key']:'later'}),ctx,db)
    assert D(preview['bill']['milk_amount'])==4200 and D(preview['owner_reserve'])==150
    assert db.query(CustomerBill).count()==db.query(V3Notification).count()==0
    approve_rule(db,ctx,r['id'],preview['activation_digests'][str(r['id'])])
    clock[0]=TODAY
    change=lambda key:rules.Override(rule_key=r['rule_key'],mode='OVERRIDE',variant_key=key,effective_from=START)
    rules.bulk_types(rules.BulkType(farmer_ids=[a.id],change=change('now')),ctx,db)
    rules.save_farmer_rules(b.id,rules.FarmerChanges(changes=[change('later')]),ctx,db)
    for f in (a,b):v3(db,ctx,f,day=START,litres='100')
    db.commit()
    bills={x['customer_id']:x for x in bill_preview(ctx,START,TODAY,db)['bills']}
    assert D(bills[a.id]['milk_lines'][0]['rate'])==D('42.5')
    assert D(bills[b.id]['milk_lines'][0]['rate'])==41
    assert D(bills[b.id]['custom_rule_deferred'][0]['amount'])==150
    with pytest.raises(HTTPException) as denied:
        rules.save_workspace(rules.UISettings(basic=['anamat'],mobile=[r['rule_key'],'anamat']),ctx,db)
    assert denied.value.status_code==403
    again={x['customer_id']:x for x in bill_preview(ctx,START,TODAY,db)['bills']}
    assert [bills[f.id]['payable'] for f in (a,b)]==[again[f.id]['payable'] for f in (a,b)]
    with pytest.raises(HTTPException):rules.save_farmer_rules(a.id,rules.FarmerChanges(changes=[change('not-a-type')]),ctx,db)
    assert db.query(DairyRuleOverride).count()==2


def test_farmer_create_and_edit_save_types_together(fx,clock):
    db,ctx,_=fx
    ctx.membership=SimpleNamespace(role='OWNER')
    r=add(db,ctx,spec('QUANTITY','1',assignment_required=True))
    clock[0]=TODAY
    change=rules.Override(rule_key=r['rule_key'],mode='OVERRIDE',effective_from=START,amount=D(2),base_litres=D(50))
    body=OwnerFarmerCreate(name='New farmer',milk_category='COW1',bachat_per_litre=D(0),payout_method='CASH',rule_changes=[change])
    result=owner_create_farmer(body,ctx,db)
    fid=result['id']
    assert db.query(DairyRuleOverride).filter_by(farmer_id=fid).one().settings['base_litres']=='50'
    saved=update_complete_farmer(fid,OwnerFarmerCompleteEdit(name='Renamed farmer',milk_category='COW1',bachat_per_litre=D(0),expected_version=1,payout_method='CASH',
        rule_changes=[change.model_copy(update={'mode':'EXEMPT','amount':None,'base_litres':None})]),ctx,db)
    assert saved['name']=='Renamed farmer'
    assert db.query(DairyRuleOverride).filter_by(farmer_id=fid).one().settings['mode']=='EXEMPT'
