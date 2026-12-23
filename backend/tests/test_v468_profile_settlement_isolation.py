"""A profile-only bank/rate edit must never rewrite an advance or a finalized bill."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from copy import deepcopy

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from app.models import Advance, AdvanceRepayment, CustomerBill, DairyBankBranch, V3Notification, V3OutboxEvent
from app.routes.centers import OwnerFarmerCompleteEdit, update_complete_farmer
from app.routes.experience import AdvanceIn, give_advance, advances, bill_preview, finalize_billing, DateRange
from app.services.banking import decrypt_details, masked_details
from test_v381_billing_v3_reconciliation import fx, v3, START, END

D=Decimal
NEXT_START=END+timedelta(days=1)
NEXT_END=END+timedelta(days=10)


def test_profile_bank_edit_advance_repayment_and_finalized_bill_are_isolated(fx, monkeypatch):
    db,ctx,farmer=fx
    ctx.membership=SimpleNamespace(role='OWNER')
    monkeypatch.setenv('BANK_DATA_KEY',Fernet.generate_key().decode())
    bank=dict(beneficiary_name='Farmer A',account_number='000011112222',
              confirm_account_number='000011112222',bank_name='State Bank of India',
              branch_name='Satral',ifsc='SBIN0001234',account_type='CURRENT',payment_mode='RTGS')
    profile=dict(name='Farmer A',phone='9000000001',milk_category='COW1',
                 bachat_per_litre='0',term_interest_rate='2.5',
                 financial_effective_from=START,payout_method='BANK')
    result=update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
        **profile,expected_version=1,bank_details=bank),ctx,db)
    assert result['version']==2
    assert masked_details(decrypt_details(farmer.bank_details_encrypted))['masked_account'].endswith('2222')
    assert '000011112222' not in farmer.bank_details_encrypted
    # Installments are supplied ONLY through the existing new-advance API.
    a=give_advance(AdvanceIn(customer_id=farmer.id,principal=1000,installment=600,
        advance_date=START,request_id='v468-advance-one-request'),ctx,db)
    b=give_advance(AdvanceIn(customer_id=farmer.id,principal=500,installment=200,
        advance_date=START,term_interest_rate=1,request_id='v468-advance-two-request'),ctx,db)
    assert a['rate_source']=='FARMER_TERM_DEFAULT' and b['rate_source']=='ADVANCE'
    # Idempotent advance retry cannot create another loan or message.
    again=give_advance(AdvanceIn(customer_id=farmer.id,principal=1000,installment=600,
        advance_date=START,request_id='v468-advance-one-request'),ctx,db)
    assert again['id']==a['id'] and again['created'] is False
    assert db.query(Advance).count()==2
    assert db.query(V3Notification).filter_by(kind='ADVANCE_DISBURSED').count()==2
    assert db.query(V3OutboxEvent).filter_by(event_type='ADVANCE_DISBURSED').count()==2
    v3(db,ctx,farmer,litres='30')
    db.commit()
    p=bill_preview(ctx,START,END,db)['bills'][0]
    assert D(p['advance_principal'])==800 and D(p['advance_interest'])==30
    first=finalize_billing(DateRange(start=START,end=END),ctx,db)
    old_bill=deepcopy(db.query(CustomerBill).filter_by(period_id=first['period_id']).one().snapshot)
    assert db.get(Advance,a['id']).outstanding==400
    assert db.get(Advance,b['id']).outstanding==300
    old_loans=deepcopy(advances(ctx,farmer.id,db))
    prior_cipher=farmer.bank_details_encrypted
    # Same profile save as the existing app: missing or invalid confirmation
    # must fail atomically, with no profile, loan or settlement mutation.
    invalid={**bank,'account_number':'000033334444','confirm_account_number':'000033334445'}
    with pytest.raises(HTTPException) as error:
        update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
            **profile,expected_version=2,bank_details=invalid),ctx,db)
    assert error.value.status_code==422
    db.rollback()
    assert farmer.bank_details_encrypted==prior_cipher
    assert advances(ctx,farmer.id,db)==old_loans
    # Change the bank details using a saved branch reference, plus the existing
    # farmer-level interest default for future advances (not existing loans).
    updated={**profile,'term_interest_rate':'3.0','financial_effective_from':NEXT_START}
    replacement={**bank,'account_number':'000033334444','confirm_account_number':'000033334444',
                 'saved_branch_ifsc':bank['ifsc']}
    result=update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
        **updated,expected_version=2,bank_details=replacement),ctx,db)
    assert result['version']==3
    assert db.query(DairyBankBranch).count()==1
    assert masked_details(decrypt_details(farmer.bank_details_encrypted))['masked_account'].endswith('4444')
    assert advances(ctx,farmer.id,db)==old_loans
    assert db.query(CustomerBill).filter_by(period_id=first['period_id']).one().snapshot==old_bill
    # No banking payload on a contact-only save must preserve the encrypted account.
    cipher=farmer.bank_details_encrypted
    contact={**updated,'name':'Farmer Renamed'}
    update_complete_farmer(farmer.id,OwnerFarmerCompleteEdit(
        **contact,expected_version=3,bank_details=None),ctx,db)
    assert farmer.bank_details_encrypted==cipher
    # Next advance inherits the updated farmer rate. Existing advance
    # installments and rates remain the original independently stored values.
    c=give_advance(AdvanceIn(customer_id=farmer.id,principal=200,installment=100,
        advance_date=NEXT_START,request_id='v468-advance-three-request'),ctx,db)
    assert D(c['term_interest_rate'])==3
    assert db.get(Advance,a['id']).installment==600 and db.get(Advance,a['id']).term_interest_rate==D('2.5')
    assert db.get(Advance,b['id']).installment==200 and db.get(Advance,b['id']).term_interest_rate==1
    v3(db,ctx,farmer,day=NEXT_START,litres='30')
    db.commit()
    p=bill_preview(ctx,NEXT_START,NEXT_END,db)['bills'][0]
    assert D(p['advance_principal'])==700 and D(p['advance_interest'])==19
    second=finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)
    assert not second['already_finalized']
    assert finalize_billing(DateRange(start=NEXT_START,end=NEXT_END),ctx,db)['already_finalized']
    assert db.get(Advance,a['id']).outstanding==0
    assert db.get(Advance,b['id']).outstanding==100
    assert db.get(Advance,c['id']).outstanding==100
    assert db.query(AdvanceRepayment).count()==5
    assert db.query(CustomerBill).filter_by(period_id=first['period_id']).one().snapshot==old_bill
