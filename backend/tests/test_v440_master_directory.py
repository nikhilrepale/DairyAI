"""v440: server-assigned master codes and tenant-scoped bank metadata."""
from test_v429_production import env


def test_generated_codes_are_stable_and_include_inactive_workers(env):
    client, tokens, _, _, _, center, session, _ = env
    owner, other = tokens['OWNER'], tokens['OWNER2']
    centres='/api/v3/centers'
    first=client.post(centres,headers=owner,json={'name':'North centre'})
    second=client.post(centres,headers=owner,json={'name':'West centre'})
    assert first.status_code==201,first.text
    assert second.status_code==201,second.text
    assert first.json()['code'].startswith('CC')
    assert first.json()['code']!=second.json()['code']
    assert client.put(centres+'/'+str(first.json()['id']),headers=other,json={'name':'Wrong tenant','code':first.json()['code']}).status_code==404
    workers='/api/v2/payroll/workers'
    body={'full_name':'Milk worker','monthly_salary':'15000'}
    first=client.post(workers,headers=owner,json=body)
    assert first.status_code==201,first.text
    assert client.put(workers+'/'+str(first.json()['id']),headers=owner,json={**body,'active':False}).status_code==200
    second=client.post(workers,headers=owner,json=body)
    assert second.status_code==201,second.text
    assert int(second.json()['code'])==int(first.json()['code'])+1
    collector=client.post('/api/v2/payroll/collector-workers',headers=owner,json={
        **body,'full_name':'New collector','phone':'9123456781','center_id':center})
    assert collector.status_code==201,collector.text
    assert int(collector.json()['code'])==int(second.json()['code'])+1
    updated=client.put('/api/v2/payroll/collector-workers/'+str(collector.json()['id']),headers=owner,json={
        **body,'full_name':'New collector','phone':'9123456781','center_id':center,
        'collector_user_id':collector.json()['collector_user_id'],'monthly_salary':'16000'})
    assert updated.status_code==200,updated.text
    listed={w['id']:w for w in client.get(workers,headers=owner).json()['workers']}
    for r in [first,second,collector]:
        assert listed[r.json()['id']]['code']==r.json()['code']
    duplicate=client.post(workers,headers=owner,json={**body,'employee_code':second.json()['code']})
    assert duplicate.status_code==409


def test_bank_directory_learns_successful_worker_and_farmer_bank_details_without_accounts(env):
    client,tokens,ids,_,_,_,_,_=env
    owner,other=tokens['OWNER'],tokens['OWNER2']
    bank={'beneficiary_name':'Fixture Worker','account_number':'000123456789','confirm_account_number':'000123456789',
          'ifsc':'ABCD0123456','bank_name':'Sample Bank','branch_name':'Satral','payment_mode':'NEFT'}
    path='/api/v3/banks/directory'
    assert client.get(path,headers=owner).json()=={'complete':True,'branches':[]}
    body={'full_name':'Fixture Worker','monthly_salary':'15000','bank_details':bank}
    bad=client.post('/api/v2/payroll/workers',headers=owner,json={**body,'bank_details':{**bank,'confirm_account_number':'000123456780'}})
    assert bad.status_code==422
    assert client.get(path,headers=owner).json()['branches']==[]
    good=client.post('/api/v2/payroll/workers',headers=owner,json=body)
    assert good.status_code==201,good.text
    response=client.get(path,headers=owner)
    assert response.json()=={'complete':True,'branches':[{'bank_name':'Sample Bank','branch_name':'Satral','ifsc':'ABCD0123456'}]}
    assert '000123456789' not in response.text and 'Fixture Worker' not in response.text
    assert client.get(path,headers=other).json()['branches']==[]
    assert client.get(path).status_code==401
    second={**bank,'beneficiary_name':'Farmer','ifsc':'ABCD0654321'}
    saved=client.put('/api/v2/bank/customers/'+str(ids[0]),headers=owner,json=second)
    assert saved.status_code==200,saved.text
    assert len(client.get(path,headers=owner).json()['branches'])==2
    # Repeated save of the same routing information is an upsert, not a duplicate.
    assert client.put('/api/v2/bank/customers/'+str(ids[0]),headers=owner,json=second).status_code==200
    assert len(client.get(path,headers=owner).json()['branches'])==2
