"""V3.8 complete farmer editor: atomic update, tenant/privacy and version checks."""
from cryptography.fernet import Fernet
from test_ecosystem_flow import env, setup


def request_payload(version=1, **changes):
    body={
        'name':'Farmer Updated', 'phone':'9000000011', 'whatsapp_phone':'9000000012',
        'village':'Updated Village', 'center_id':None, 'expected_version':version,
        'government_farmer_id':'FARM-44', 'milk_category':'COW2',
        'bachat_per_litre':'1.25', 'annual_interest_rate':'8.5',
        'financial_effective_from':'2026-11-21', 'cow_ids':['COW-22'],
        'pan':None, 'aadhaar_last4':'1234', 'verified':True,
    }
    body.update(changes)
    return body


def test_complete_edit_updates_all_existing_fields_atomically(env, monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY', Fernet.generate_key().decode())
    owner, actors, first, second=setup(env,'FULL38A')
    from app.database import SessionLocal
    from app.models import DairyCenter
    with SessionLocal() as db:
        center=db.query(DairyCenter).first()
        assert center
        center_id=center.id
    payload=request_payload(center_id=center_id,pan='ABCDE1234F')
    res=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=owner,json=payload)
    assert res.status_code==200,res.text
    assert res.json()['version']==2
    register=env.get('/api/v3/owner/farmer-register',headers=owner).json()['rows']
    row=next(x for x in register if x['id']==first)
    assert row['name']=='Farmer Updated' and row['whatsapp_phone']=='9000000012'
    assert row['milk_category']=='COW2' and row['government_farmer_id']=='FARM-44'
    assert row['cow_ids']==['COW-22'] and row['aadhaar_last4']=='1234'
    assert row['pan_configured'] is True and row['center_id']==center_id
    assert 'ABCDE1234F' not in str(row)
    p=env.get(f'/api/v3/farmer-profiles/{first}',headers=owner).json()
    assert p['version']==2 and p['verified'] is True
    denied=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=actors['COLLECTOR'],json=payload)
    assert denied.status_code==403
    stale=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=owner,json=payload)
    assert stale.status_code==409


def test_invalid_update_never_partially_changes_contact_or_center(env):
    owner, _, first, second=setup(env,'FULL38B')
    before=env.get('/api/v3/owner/farmer-register',headers=owner).json()['rows']
    original=next(x for x in before if x['id']==first)
    invalid=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=owner,
                    json=request_payload(center_id=999999))
    assert invalid.status_code==404
    invalid=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=owner,
                    json=request_payload(cow_ids=['A','A']))
    assert invalid.status_code==422
    after=env.get('/api/v3/owner/farmer-register',headers=owner).json()['rows']
    got=next(x for x in after if x['id']==first)
    assert got['name']==original['name']
    assert got['whatsapp_phone']==original['whatsapp_phone']
    assert got['milk_category']==original['milk_category']


def test_bank_information_cannot_be_written_through_profile_api(env):
    owner, _, first, _=setup(env,'FULL38C')
    # Incomplete bank data must be rejected atomically, never persisted as plaintext.
    payload=request_payload(bank_details={'account_number':'000012345678'})
    res=env.put(f'/api/v3/owner/farmers/{first}/complete',headers=owner,json=payload)
    assert res.status_code==422,res.text
    row=env.get('/api/v3/owner/farmer-register',headers=owner).json()['rows'][0]
    assert not row['bank_configured']


def test_complete_farmer_saves_profile_bank_and_full_aadhaar_in_one_transaction(env, monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY', Fernet.generate_key().decode())
    owner, _, farmer_id, _ = setup(env, 'FULL375')
    bank = {'bank_name':'स्टेट बँक', 'branch_name':'सात्राळ',
            'beneficiary_name':'दिलीप रेपाळे', 'ifsc':'SBIN0000431',
            'account_number':'000012345678', 'confirm_account_number':'000012345678',
            'account_type':'SAVINGS','payment_mode':'NEFT'}
    payload=request_payload(bank_details=bank, aadhaar_number='1234 5678 9012',
                            aadhaar_consent=True, aadhaar_last4=None)
    res=env.put(f'/api/v3/owner/farmers/{farmer_id}/complete',headers=owner,json=payload)
    assert res.status_code==200,res.text
    from app.database import SessionLocal
    from app.models import Customer, FarmerMasterProfile, DairyBankBranch
    from app.services.banking import decrypt_details
    with SessionLocal() as db:
        farmer=db.query(Customer).filter_by(id=farmer_id).one()
        profile=db.query(FarmerMasterProfile).filter_by(farmer_id=farmer_id).one()
        assert '123456789012' not in profile.aadhaar_encrypted
        assert '000012345678' not in farmer.bank_details_encrypted
        assert decrypt_details(profile.aadhaar_encrypted)['aadhaar']=='123456789012'
        assert decrypt_details(farmer.bank_details_encrypted)['bank_name']=='स्टेट बँक'
        assert db.query(DairyBankBranch).filter_by(ifsc='SBIN0000431').first()
    result=env.get(f'/api/v3/farmer-profiles/{farmer_id}',headers=owner).json()
    assert result['aadhaar_last4']=='9012'
    assert '123456789012' not in str(result)
    bank_response=env.get(f'/api/v2/bank/customers/{farmer_id}',headers=owner).json()
    assert bank_response['masked_account'].endswith('5678')


def test_full_aadhaar_requires_consent_and_invalid_ifsc_does_not_save(env, monkeypatch):
    monkeypatch.setenv('BANK_DATA_KEY', Fernet.generate_key().decode())
    owner, _, farmer_id, _ = setup(env, 'FULL375B')
    without_consent=request_payload(aadhaar_number='123456789012',aadhaar_consent=False)
    res=env.put(f'/api/v3/owner/farmers/{farmer_id}/complete',headers=owner,json=without_consent)
    assert res.status_code==422
    wrong_ifsc={ 'beneficiary_name':'Nikhil Repale','account_number':'000012345678',
        'confirm_account_number':'000012345678', 'ifsc':'SBIN1000431'}
    res=env.put(f'/api/v3/owner/farmers/{farmer_id}/complete',headers=owner,
                json=request_payload(bank_details=wrong_ifsc,name='Should Not Save'))
    assert res.status_code==422
    assert 'fifth character' in res.json()['detail']
    from app.database import SessionLocal
    from app.models import Customer
    with SessionLocal() as db:
        farmer=db.query(Customer).filter_by(id=farmer_id).one()
        assert farmer.name!='Should Not Save'
        assert not farmer.bank_details_encrypted
