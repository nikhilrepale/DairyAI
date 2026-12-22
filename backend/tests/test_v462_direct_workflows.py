"""v462 acceptance checks: completed entries, private drafts, cancellation and repricing."""
from uuid import uuid4
from decimal import Decimal
from test_ecosystem_flow import env, setup, collect


def test_complete_milk_rate_revision_and_cancellation(env):
    owner, users, farmer, _ = setup(env, 'DIRECT462')
    base='/api/v3/owner/workflow'
    inbox=lambda: env.get('/api/v3/notifications',headers=users['FARMER']).json()['notifications']
    for d in (11,12,13):
        body={'roll':'101','quantity_litres':'5.0','collection_date':f'2026-11-{d}',
              'shift':'morning','client_request_id':str(uuid4()),'fat':'3.5','snf':'8.5'}
        created=env.post(base+'/manual',headers=owner,json=body)
        assert created.status_code==201,created.text
        assert created.json()['stage']=='SENT'
        assert env.post(base+'/manual',headers=owner,json=body).json()['created'] is False
    assert len(inbox())==3
    prior=env.get(base+f'/farmers/{farmer}/previous',params={'before':'2026-11-14','shift':'morning','milk_type':'cow'},headers=owner)
    assert Decimal(prior.json()['volume_baseline'])==5
    provisional=collect(env,users['COLLECTOR'],farmer,'morning',day='2026-11-14')
    assert provisional.status_code==201,provisional.text
    assert len(inbox())==3
    edit=env.put('/api/v3/owner/term-ledger/milk/'+str(provisional.json()['id']),headers=owner,json={
        'expected_version':provisional.json()['version'],'litres':'15','fat':'3.5','snf':'8.5','reason':'Owner checked'})
    assert edit.status_code==200,edit.text
    assert edit.json()['row']['state']=='SENT' and Decimal(edit.json()['row']['amount'])==600
    assert len(inbox())==4
    old=env.get('/api/rate-charts/current?milk_type=cow&on=2026-11-14',headers=owner).json()['chart']
    update=env.put('/api/rate-charts/current',headers=owner,json={'name':'Revised','milk_type':'cow',
        'chart_type':'FIXED_RATE','fixed_rate':'42','effective_from':'2026-11-14','match_policy':'EXACT_MATCH',
        'entries':[],'expected_active_id':old['id'],'reprice_term':True})
    assert update.status_code==200,update.text
    assert update.json()['effective_from']=='2026-11-11'
    assert len([n for n in inbox() if n['kind']=='RATE_CHANGED'])==1
    ledger=env.get('/api/v3/owner/term-ledger/milk?start=2026-11-11&end=2026-11-20',headers=owner)
    assert ledger.status_code==200,ledger.text
    rows=ledger.json()['rows']
    assert sum(Decimal(r['amount']) for r in rows)==1260
    row=next(r for r in rows if r['id']==created.json()['id'])
    cancelled=env.put('/api/v3/owner/term-ledger/milk/'+str(row['id']),headers=owner,json={
        'expected_version':row['version'],'litres':0,'reason':'Wrong entry'})
    assert cancelled.status_code==200,cancelled.text
    assert cancelled.json()['deleted']
    assert env.post(base+'/manual',headers=owner,json=body).status_code==409
    assert any(n['kind']=='MILK_CANCELLED' for n in inbox())


def test_sale_reprice_and_void(env):
    owner, users, farmer, _=setup(env,'SALE462')
    def activate(rate,expected=None,retro=False):
        return env.put('/api/rate-charts/current',headers=owner,json={'name':'Sale','milk_type':'cow',
          'purpose':'SALE','chart_type':'FIXED_RATE','fixed_rate':rate,'effective_from':'2026-11-12',
          'match_policy':'EXACT_MATCH','entries':[],'expected_active_id':expected,'reprice_term':retro})
    old=activate('45')
    assert old.status_code==200,old.text
    payload={'dispatch_date':'2026-11-12','shift':'morning','milk_type':'cow','buyer':'Buyer','litres':'10',
             'fat':'3.5','snf':'8.5','expected_chart_id':old.json()['id'],'request_id':str(uuid4())}
    sale=env.post('/api/v2/milk-sales',headers=owner,json=payload)
    assert sale.status_code==201,sale.text
    updated=activate('50',old.json()['id'],True)
    assert updated.status_code==200,updated.text
    result=env.get('/api/v2/milk-sales?day=2026-11-12&start=2026-11-11&end=2026-11-20',headers=owner)
    assert result.status_code==200,result.text
    row=result.json()['rows'][0]
    assert Decimal(row['amount'])==500 and row['version']==2
    assert env.delete('/api/v2/milk-sales/'+str(row['id'])+'?expected_version=2',headers=owner).status_code==200
    assert not env.get('/api/v2/milk-sales?day=2026-11-12',headers=owner).json()['rows']
    assert env.post('/api/v2/milk-sales',headers=owner,json=payload).status_code==409
    assert not env.get('/api/v3/notifications',headers=users['FARMER']).json()['notifications']
