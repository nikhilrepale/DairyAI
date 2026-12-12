from uuid import uuid4
from test_ecosystem_flow import env, setup


def test_daily_and_term_pending(env):
    owner, _, farmer, second = setup(env, 'V418')
    root = '/api/v3/owner/workflow'
    first = env.post('/api/v3/owner/term-ledger/milk', headers=owner, json=dict(farmer_id=farmer, collection_date='2026-11-12', shift='evening', milk_type='cow', litres='5', fat='4', snf='8', request_id=str(uuid4())))
    assert first.status_code == 201, first.text
    body = dict(roll='102', collection_date='2026-11-13', shift='morning', quantity_litres='6', fat='4', snf='8', client_request_id=str(uuid4()))
    for _ in range(2):
        result = env.post(root+'/manual', headers=owner, json=body)
        assert result.status_code == 201, result.text
    days = env.get(root+'/pending-days', headers=owner).json()['days']
    assert sum(d['check']+d['ready'] for d in days) == 2
    assert len(days) == 2
