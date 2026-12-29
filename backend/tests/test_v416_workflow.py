from uuid import uuid4
from test_ecosystem_flow import env, setup


def test_term_entry_pending_and_advance_notice(env):
    owner, users, farmer, second = setup(env, 'V416')
    body = dict(roll='101', expected_farmer_id=farmer, submission_mode='REVIEW', payload_schema_version=2, collection_date='2026-11-12', shift='evening', milk_type='cow', quantity_litres='5', fat='4', snf='8', client_request_id=str(uuid4()))
    saved = env.post('/api/v3/owner/workflow/manual', headers=owner, json=body)
    assert saved.status_code == 201, saved.text
    root = '/api/v3/owner/workflow'
    pending = env.get(root+'/pending-days?start=2026-11-11&end=2026-11-20', headers=owner)
    assert pending.json()['days'] == [dict(date='2026-11-12', shift='evening', check=0, ready=1)]
    assert env.get(root+'/pending-days', headers=users['FARMER']).status_code == 403
    assert env.get(root+'/register?stage=READY&collection_date=2026-11-12&shift=evening', headers=owner).json()['rows'][0]['farmer_id'] == farmer
    customers = env.get('/api/customers', headers=owner).json()
    assert {x['id'] for x in customers} == {farmer, second}
    advance = dict(customer_id=farmer, principal='1000', installment='100', advance_date='2026-11-12', request_id=str(uuid4()))
    first = env.post('/api/v2/advances', headers=owner, json=advance)
    assert first.status_code == 201, first.text
    again = env.post('/api/v2/advances', headers=owner, json=advance)
    assert again.status_code == 201 and again.json()['id'] == first.json()['id']
    assert env.post('/api/v2/advances', headers=owner, json={**advance, 'principal':'2000'}).status_code == 409
    notes = env.get('/api/v3/notifications', headers=users['FARMER']).json()['notifications']
    assert len([n for n in notes if n['kind']=='ADVANCE_DISBURSED']) == 1
