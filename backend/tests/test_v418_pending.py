from uuid import uuid4
from test_ecosystem_flow import env, setup


def test_daily_and_term_pending(env):
    owner, _, farmer, second = setup(env, 'V418')
    root = '/api/v3/owner/workflow'
    first = env.post('/api/v3/owner/workflow/manual', headers=owner, json=dict(roll='101', expected_farmer_id=farmer, submission_mode='REVIEW', payload_schema_version=2, collection_date='2026-11-12', shift='evening', milk_type='cow', quantity_litres='5', fat='4', snf='8', client_request_id=str(uuid4())))
    assert first.status_code == 201, first.text
    body = dict(roll='102', submission_mode='REVIEW', payload_schema_version=2, collection_date='2026-11-13', shift='morning', quantity_litres='6', fat='4', snf='8', client_request_id=str(uuid4()))
    for _ in range(2):
        result = env.post(root+'/manual', headers=owner, json=body)
        assert result.status_code == 201, result.text
    days = env.get(root+'/pending-days', headers=owner).json()['days']
    assert sum(d['check']+d['ready'] for d in days) == 2
    assert len(days) == 2
    pending = env.get(root+'/pending-entries', headers=owner).json()
    assert pending['total_pending'] == 2
    assert len(pending['rows']) == 2
    row = pending['rows'][0]
    result = env.post(root+f'/collections/{row["id"]}/confirm-send',headers=owner,json=dict(expected_version=row['version'],quantity_litres=row['litres'],fat=row['fat'],snf=row['snf']))
    assert result.status_code == 200, result.text
    assert env.get(root+'/pending-entries',headers=owner).json()['total_pending'] == 1
    remaining = env.get(root+'/pending-entries', headers=owner).json()['rows'][0]
    payload = {'entries': {str(remaining['id']): remaining['version']}}
    batch = env.post(root+'/pending-confirm', headers=owner, json=payload)
    assert batch.status_code == 200, batch.text
    assert batch.json()['confirmed_ids'] == [remaining['id']]
    assert env.post(root+'/pending-confirm', headers=owner, json=payload).json()['confirmed_ids'] == []
    assert env.get(root+'/pending-entries', headers=owner).json()['total_pending'] == 0
