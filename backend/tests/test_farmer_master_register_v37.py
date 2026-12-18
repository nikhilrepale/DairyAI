"""Owner register regression, privacy, center filtering and contact editing."""
from cryptography.fernet import Fernet
from sqlalchemy import event
from test_ecosystem_flow import env, setup


def test_register_joins_existing_farmer_data_with_masked_bank_details(env, monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY', Fernet.generate_key().decode())
    owner, actors, first, second = setup(env, 'MASTR1')
    assert env.put(f'/api/v3/farmer-profiles/{first}', headers=owner, json={
        'government_farmer_id':'FARM-101','milk_category':'COW2',
        'bachat_per_litre':'1.25','annual_interest_rate':'8.5',
        'cow_ids':['COW-007'], 'pan':'ABCDE1234F', 'aadhaar_last4':'4321', 'verified':True,
    }).status_code==200
    bank=env.put(f'/api/v2/bank/customers/{first}',headers=owner,json={
        'beneficiary_name':'Farmer One', 'account_number':'000012345678',
        'confirm_account_number':'000012345678','ifsc':'ABCD0123456',
        'bank_name':'Sample Cooperative','branch_name':'Village Branch',
        'payment_mode':'NEFT',
    })
    assert bank.status_code==200,bank.text
    changed=env.put(f'/api/v3/owner/farmers/{first}/contact',headers=owner,json={
        'phone':'9876543210','whatsapp_phone':'9123456780','village':'Kandgaon'})
    assert changed.status_code==200,changed.text
    response=env.get('/api/v3/owner/farmer-register',headers=owner)
    assert response.status_code==200,response.text
    data=response.json();assert data['total']==2
    row=next(r for r in data['rows'] if r['id']==first)
    assert row['code']=='101' and row['center_name']=='Main Center'
    assert row['whatsapp_phone']=='9123456780' and row['village']=='Kandgaon'
    assert row['milk_category']=='COW2' and row['government_farmer_id']=='FARM-101'
    assert row['verified'] is True and row['pan_configured'] is True
    assert row['aadhaar_last4']=='4321' and row['cow_ids']==['COW-007']
    assert row['bank_name']=='Sample Cooperative' and row['masked_account'].endswith('5678')
    assert row['payment_mode']=='NEFT'
    assert '000012345678' not in response.text and 'ABCDE1234F' not in response.text
    assert env.get('/api/v3/owner/farmer-register',headers=actors['COLLECTOR']).status_code==403
    assert env.get('/api/v3/owner/farmer-register',headers=actors['FARMER']).status_code==403
    assert env.put(f'/api/v3/owner/farmers/{first}/contact',headers=actors['COLLECTOR'],json={'phone':'x'}).status_code==403


def test_register_fast_filter_and_page_without_n_plus_one(env):
    owner, actors, first, second=setup(env,'MASTR2')
    from app.database import SessionLocal, engine
    from app.models import Customer
    with SessionLocal() as db:
        for i in range(3,103):
            db.add(Customer(dairy_id=1,code=f'{i:04}',name=f'Farmer {i:04}',active=True))
        db.commit()
    statements=[]
    def capture(conn,cursor,stmt,parameters,context,executemany):
        if stmt.strip().lower().startswith('select'):statements.append(stmt)
    event.listen(engine,'before_cursor_execute',capture)
    try:
        small=env.get('/api/v3/owner/farmer-register?limit=1',headers=owner)
        assert small.status_code==200,small.text
        single_count=len(statements)
        statements.clear()
        response=env.get('/api/v3/owner/farmer-register?limit=100',headers=owner)
    finally:
        event.remove(engine,'before_cursor_execute',capture)
    assert response.status_code==200,response.text
    assert response.json()['total']==102
    assert len(response.json()['rows'])==100
    assert response.json()['next_offset']==100
    assert len(statements)==single_count, f'Unexpected N+1: 1 row={single_count}, 100 rows={len(statements)}'
    assert len(statements)<=12, f'Unexpected fixed query overhead: {len(statements)}'
    result=env.get('/api/v3/owner/farmer-register?limit=100&offset=100',headers=owner)
    assert len(result.json()['rows'])==2
    filtered=env.get('/api/v3/owner/farmer-register?q=101',headers=owner)
    assert [r['code'] for r in filtered.json()['rows']]==['101']
    no_match=env.get('/api/v3/owner/farmer-register?q=DOESNOTEXIST',headers=owner)
    assert no_match.json()['total']==0 and no_match.json()['rows']==[]


def test_register_center_filter_and_ledger_balance_matches_existing_api(env):
    owner, actors, first, second=setup(env,'MASTR3')
    center=env.post('/api/v3/centers',headers=owner,json={'code':'SECOND','name':'Second Center'}).json()['id']
    assert env.put(f'/api/v3/centers/{center}/farmers/{second}',headers=owner).status_code==200
    data=env.get(f'/api/v3/owner/farmer-register?center_id={center}',headers=owner)
    assert data.status_code==200
    assert [r['id'] for r in data.json()['rows']]==[second]
    from app.database import SessionLocal
    from app.models import LedgerEntry, Advance
    from datetime import date
    from decimal import Decimal
    with SessionLocal() as db:
        db.add(LedgerEntry(dairy_id=1,customer_id=first,entry_type='milk_credit',amount=Decimal('500'),reference='register-test-milk',entry_date=date(2026,11,1)))
        db.add(LedgerEntry(dairy_id=1,customer_id=first,entry_type='advance_disbursed',amount=Decimal('-200'),reference='register-test-advance',entry_date=date(2026,11,1)))
        db.add(Advance(dairy_id=1,customer_id=first,principal=Decimal('200'),outstanding=Decimal('200'),installment=Decimal('50'),advance_date=date(2026,11,1),created_by=1))
        db.commit()
    farmer=next(r for r in env.get('/api/v3/owner/farmer-register',headers=owner).json()['rows'] if r['id']==first)
    assert farmer['ledger_balance']=='500.00' and farmer['advance_outstanding']=='200.00'
    assert farmer['advance_installment']=='50.00'
    old=next(r for r in env.get('/api/customers',headers=owner).json() if r['id']==first)
    assert old['balance']==500.0


def test_optional_whatsapp_phone_is_used_for_account_share(env, monkeypatch):
    monkeypatch.setenv('WHATSAPP_MODE', 'click_to_chat')
    owner, _, farmer_id, _ = setup(env, 'MASTR4')
    updated = env.put(f'/api/v3/owner/farmers/{farmer_id}/contact', headers=owner, json={
        'phone':'9876543210', 'whatsapp_phone':'9123456780', 'village':'Village'})
    assert updated.status_code == 200
    share = env.post(f'/api/customers/{farmer_id}/whatsapp', headers=owner)
    assert share.status_code == 200, share.text
    assert share.json()['mode'] == 'click_to_chat'
    assert 'wa.me/919123456780' in share.json()['url']
    assert share.json()['sent'] is False
