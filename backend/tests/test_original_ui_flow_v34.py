"""V3.4 behavior behind the original Marathi UI, term corrections and farmer registration."""
from uuid import uuid4
from datetime import date
from cryptography.fernet import Fernet
from test_ecosystem_flow import env, setup, collect


def test_center_queue_pending_filter_and_term_corrections(env):
    owner, actors, farmer, second = setup(env)
    first = collect(env, actors['COLLECTOR'], farmer, 'morning', day='2026-11-12')
    assert first.status_code == 201, first.text
    other = collect(env, actors['COLLECTOR'], second, 'morning', qty='6.5', day='2026-11-12')
    assert other.status_code == 201
    overview = env.get('/api/v3/owner/workflow/centers-summary?collection_date=2026-11-12&shift=morning',headers=owner)
    assert overview.status_code == 200, overview.text
    assert overview.json()['centers'][0]['check'] == 2
    assert overview.json()['centers'][0]['ready'] == 0
    filtered = env.get('/api/v3/owner/workflow/pending-entries?start=2026-11-12&end=2026-11-12',headers=owner)
    assert {x['code'] for x in filtered.json()['rows']} == {'101','102'}
    assert env.get('/api/v3/owner/term-ledger/milk?start=2026-11-11&end=2026-11-20',headers=actors['COLLECTOR']).status_code == 403
    assert env.get('/api/v3/owner/workflow/centers-summary?collection_date=2026-11-12&shift=morning',headers=actors['COLLECTOR']).status_code == 403

    priced = env.post('/api/v3/collections/'+str(first.json()['id'])+'/quality',headers=actors['TESTER'],json={'fat':'4.2','snf':'8.5'})
    assert priced.status_code == 201,priced.text
    assert env.post('/api/v3/owner/workflow/send',headers=owner,json={'collection_date':'2026-11-12','shift':'morning'}).status_code==200
    term = env.get('/api/v3/owner/term-ledger/milk?start=2026-11-11&end=2026-11-20&q=101',headers=owner)
    assert term.status_code == 200,term.text
    assert len(term.json()['rows']) == 1
    row = term.json()['rows'][0]
    assert row['amount'] == '340.00' and row['quality_approved'] is True

    endpoint = '/api/v3/owner/term-ledger/milk/'+str(row['id'])
    correction = {'expected_version':row['version'],'litres':'9.500','fat':'4.2','snf':'8.5','reason':'Verified corrected meter reading'}
    changed = env.put(endpoint,headers=owner,json=correction)
    assert changed.status_code==200,changed.text
    assert changed.json()['row']['amount']=='380.00' and changed.json()['farmer_notified'] is True
    assert env.put(endpoint,headers=owner,json=correction).status_code==409
    assert env.put(endpoint,headers=actors['COLLECTOR'],json={**correction,'expected_version':changed.json()['row']['version']}).status_code==403
    notes=env.get('/api/v3/notifications',headers=actors['FARMER']).json()['notifications']
    assert any(n['kind'].startswith('MILK_CORRECTED_V') for n in notes)

    from app.database import SessionLocal
    from app.models import AuditLog, BillingPeriod
    with SessionLocal() as db:
        log=db.query(AuditLog).filter_by(action='term_milk_corrected').one()
        assert log.details['before']['amount']=='340.00'
        assert log.details['after']['amount']=='380.00'
        db.add(BillingPeriod(dairy_id=1,start_date=date(2026,11,11),end_date=date(2026,11,20),status='FINALIZED'))
        db.commit()
    blocked=env.put(endpoint,headers=owner,json={**correction,'expected_version':changed.json()['row']['version'],'litres':'10.000'})
    assert blocked.status_code==409 and 'finalized' in blocked.text.lower()


def test_atomic_new_farmer_with_identity_and_bank(env, monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY', Fernet.generate_key().decode())
    owner, actors, farmer, second = setup(env)
    center=env.get('/api/v3/centers',headers=owner).json()['centers'][0]['id']
    url='/api/v3/owner/farmers'
    payload={'code':'103','name':'Third Farmer','phone':'9012345678','village':'लोणी',
             'center_id':center,'government_farmer_id':'GOV-2026-444','milk_category':'COW2',
             'bachat_per_litre':'1.500','annual_interest_rate':'8.0000','financial_effective_from':'2026-11-11',
             'cow_ids':['COW-ID-01'],'pan':'ABCDE1234F','aadhaar_last4':'6732','verified':False,
             'bank_details':{'beneficiary_name':'Third Farmer','account_number':'000123451234','confirm_account_number':'000123451234',
                'ifsc':'ICIC0001234','bank_name':'ICICI Bank','branch_name':'Main village','account_type':'SAVINGS','payment_mode':'NEFT'}}
    assert env.post(url,headers=actors['COLLECTOR'],json=payload).status_code==403
    assert env.post(url,headers=owner,json={**payload,'center_id':None}).status_code==422
    created=env.post(url,headers=owner,json=payload)
    assert created.status_code==201,created.text
    profile=env.get('/api/v3/farmer-profiles/'+str(created.json()['id']),headers=owner)
    assert profile.json()['government_farmer_id']=='GOV-2026-444'
    assert profile.json()['cow_ids']==['COW-ID-01']
    assert profile.json()['aadhaar_last4']=='6732'
    assert profile.json()['milk_category']=='COW2'
    assert 'ABCDE1234F' not in str(profile.json())
    bank=env.get('/api/v2/bank/customers/'+str(created.json()['id']),headers=owner).json()
    assert bank['configured'] and bank['masked_account'].endswith('1234')
    suggestions=env.get('/api/v3/banks/suggest?q=ICICI',headers=owner)
    assert any(b['ifsc']=='ICIC0001234' for b in suggestions.json()['suggestions'])
    assert env.post(url,headers=owner,json=payload).status_code==409
