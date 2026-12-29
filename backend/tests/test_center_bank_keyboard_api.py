"""V3.1 regressions: center isolation, indexed register, confidential farmer master."""
import os
from decimal import Decimal
from uuid import uuid4

from cryptography.fernet import Fernet
from test_ecosystem_flow import env, setup, collect


def _other_center(client, auth, other):
    center=client.post('/api/v3/centers',headers=auth,json={'code':'OUTER','name':'West Center'}).json()['id']
    assert client.put(f'/api/v3/centers/{center}/farmers/{other}',headers=auth).status_code==200
    return center


def test_collector_center_only_search_register_recent_and_write(env):
    owner,actors,farmer,other=setup(env)
    center=_other_center(env,owner,other)
    c=actors['COLLECTOR']
    results=env.get('/api/v3/farmers?q=10',headers=c)
    assert results.status_code==200
    assert [x['code'] for x in results.json()['farmers']]==['101']
    register=env.get('/api/v3/collector/register?collection_date=2026-11-08&shift=morning&q=101',headers=c)
    assert register.status_code==200,register.text
    assert [x['code'] for x in register.json()['rows']]==['101']
    assert env.get('/api/v3/recent/'+str(other),headers=c).status_code==404
    assert collect(env,c,other,'morning').status_code==404
    assert env.get('/api/v3/farmers?center_id='+str(center),headers=c).status_code==403
    # Owners can see all centers and filter each.
    result=env.get('/api/v3/farmers?center_id='+str(center),headers=owner)
    assert [x['id'] for x in result.json()['farmers']]==[other]
    assert env.get('/api/v3/collector/register?collection_date=2026-11-08&shift=morning',headers=owner).status_code==403


def test_fast_register_prefills_saved_values_and_safe_corrections(env):
    owner,actors,farmer,_=setup(env)
    coll=collect(env,actors['COLLECTOR'],farmer,'morning')
    assert coll.status_code==201
    reg=env.get('/api/v3/collector/register?collection_date=2026-11-08&shift=morning',headers=actors['COLLECTOR']).json()
    row=next(x for x in reg['rows'] if x['id']==farmer)
    assert row['litres']=='8.500' and row['collection_id']==coll.json()['id']
    edit=f'/api/v3/collections/{row["collection_id"]}'
    assert env.patch(edit,headers=actors['COLLECTOR'],json={'quantity_litres':'8.750','expected_version':1}).status_code==422
    change=env.patch(edit,headers=actors['COLLECTOR'],json={'quantity_litres':'8.7','expected_version':1})
    assert change.status_code==200,change.text
    assert change.json()['version']==2 and change.json()['litres']=='8.700'
    assert env.patch(edit,headers=actors['COLLECTOR'],json={'quantity_litres':'9','expected_version':1}).status_code==409
    assert env.post(f'/api/v3/collections/{row["collection_id"]}/quality',headers=owner,
                    json={'fat':'4.2','snf':'8.5'}).status_code==201
    assert env.patch(edit,headers=actors['COLLECTOR'],json={'quantity_litres':'9','expected_version':2}).status_code==409


def test_collector_registration_is_unverified_and_scoped(env):
    owner,actors,farmer,_=setup(env)
    new=env.post('/api/v3/collector/farmers',headers=actors['COLLECTOR'],json={
        'code':'999','name':'New Farmer','phone':'1234567890','milk_category':'COW2'})
    assert new.status_code==201,new.text
    assert new.json()['verified'] is False
    assert env.post('/api/v3/collector/farmers',headers=actors['COLLECTOR'],json={
        'code':'999','name':'Duplicated'}).status_code==409
    profile=env.get('/api/v3/farmer-profiles/'+str(new.json()['id']),headers=owner).json()
    assert profile['milk_category']=='COW2' and profile['verified'] is False
    assert env.get('/api/v3/farmer-profiles/'+str(new.json()['id']),headers=actors['COLLECTOR']).status_code==403


def test_cow_ids_separate_from_cow_category_and_private_fields(env,monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    owner,actors,farmer,_=setup(env)
    body={'government_farmer_id':'MH-FARM-2026-101','milk_category':'COW2',
          'bachat_per_litre':'1.75','cow_ids':['MH-COW-0123','MH-COW-0124'],
          'pan':'ABCDE1234F','aadhaar_last4':'5678','verified':True}
    r=env.put('/api/v3/farmer-profiles/'+str(farmer),headers=owner,json=body)
    assert r.status_code==200,r.text
    got=r.json();assert got['milk_category']=='COW2' and len(got['cow_ids'])==2
    assert got['bachat_per_litre']=='1.750' and got['pan_status']=='Saved (encrypted)'
    assert 'ABCDE1234F' not in r.text
    assert env.get('/api/v3/farmer-profiles/'+str(farmer),headers=actors['FARMER']).status_code==403
    assert env.get('/api/v3/farmers?q=101',headers=actors['COLLECTOR']).json()['farmers'][0].get('government_farmer_id') is None


def test_bank_branch_saved_from_encrypted_customer_account_not_bank_name_alone(env,monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    owner,actors,farmer,_=setup(env)
    account={'beneficiary_name':'Farmer One','account_number':'0012345678',
             'confirm_account_number':'0012345678','ifsc':'ABCD0123456',
             'bank_name':'Sample Bank','branch_name':'Main Road','payment_mode':'NEFT'}
    result=env.put(f'/api/v2/bank/customers/{farmer}',headers=owner,json=account)
    assert result.status_code==200,result.text
    assert result.json()['masked_account'].endswith('5678')
    results=env.get('/api/v3/banks/suggest?q=Sample',headers=owner).json()['suggestions']
    assert results==[{'bank_name':'Sample Bank','branch_name':'Main Road','ifsc':'ABCD0123456'}]
    assert env.get('/api/v3/banks/suggest?q=Sample',headers=actors['COLLECTOR']).status_code==403
    assert '0012345678' not in result.text
    # Same bank in a second branch must remain a distinct selection.
    extra=env.post('/api/v3/banks/suggest',headers=owner,json={'bank_name':'Sample Bank',
                'branch_name':'West Road','ifsc':'ABCD0987654'})
    assert extra.status_code==201
    assert len(env.get('/api/v3/banks/suggest?q=Sample',headers=owner).json()['suggestions'])==2


def test_center_scoped_cattle_feed_sale(env):
    owner,actors,farmer,other=setup(env)
    _other_center(env,owner,other)
    from app.database import SessionLocal
    from app.models import FeedProduct
    with SessionLocal() as db:
        prod=FeedProduct(dairy_id=1,product_name='कापूस पेंड',product_code='F01',category='Feed',
                         unit='BAG',purchase_price=100,selling_price=150,stock_quantity=30,
                         average_cost=100,low_stock_threshold=2,active=True)
        db.add(prod);db.commit();product_id=prod.id
    payload={'customer_id':farmer,'sale_date':'2026-11-08','idempotency_key':str(uuid4()),
             'items':[{'product_id':product_id,'quantity':'2'}]}
    r=env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=payload)
    assert r.status_code==201,r.text
    assert r.json()['total_amount']=='300.00'
    assert env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=payload).json()['created'] is False
    payload['customer_id']=other;payload['idempotency_key']=str(uuid4())
    assert env.post('/api/v3/collector/feed-sales',headers=actors['COLLECTOR'],json=payload).status_code==404
