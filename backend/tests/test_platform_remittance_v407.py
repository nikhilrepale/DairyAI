from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
from test_platform_finance_v39 import scenario, _account, _milk


def test_monthly_export_and_verified_payment(scenario, monkeypatch):
    api, owner, farmer, did = scenario
    from app.database import SessionLocal
    from app.models import (User, PlatformAdministrator, PlatformConfiguration,
        PlatformDairyPricing, PlatformFarmerFee, PlatformRemittance)
    from app.services.banking import encrypt_details, validate_details
    from app.services import platform_remittance as service
    day = date.today()-timedelta(days=45)
    start, end = day-timedelta(days=1), day+timedelta(days=1)
    _milk(api, owner, farmer, day)
    with SessionLocal() as db:
        user=db.query(User).filter_by(email='operator@demo.invalid').one()
        db.add(PlatformAdministrator(user_id=user.id,active=True))
        db.add(PlatformConfiguration(id=1,bank_details_encrypted=encrypt_details(validate_details(_account('DairyAI Services'))),updated_by=user.id))
        db.add(PlatformDairyPricing(dairy_id=did,effective_from=start,farmer_term_fee=Decimal('.67'),owner_term_fee=Decimal('100'),collection_cycle='MONTHLY',created_by=user.id,accepted_by=user.id,accepted_at=datetime.now(timezone.utc)))
        db.commit()
    preview=f'/api/v2/billing/preview?start={start}&end={end}'
    assert Decimal(api.get(preview,headers=owner).json()['bills'][0]['platform_fee_collected'])==0
    with SessionLocal() as db:
        user=db.query(User).filter_by(email='operator@demo.invalid').one()
        db.add(PlatformFarmerFee(dairy_id=did,customer_id=farmer,effective_from=start,fee=Decimal('.67'),created_by=user.id,accepted_by=user.id,accepted_at=datetime.now(timezone.utc)))
        db.commit()
    assert Decimal(api.get(preview,headers=owner).json()['bills'][0]['platform_fee_collected'])==Decimal('.67')
    assert api.put('/api/v2/bank/dairy',headers=owner,json=_account('Dairy Debit')).status_code==200
    assert api.put(f'/api/v2/bank/customers/{farmer}',headers=owner,json=_account('Farmer')).status_code==200
    body={'start':str(start),'end':str(end)}
    result=api.post('/api/v2/billing/finalize',headers=owner,json=body)
    assert result.status_code==200,result.text
    pid=result.json()['period_id']
    assert api.post('/api/v2/billing/finalize',headers=owner,json=body).json()['already_finalized']
    with SessionLocal() as db:
        row=db.query(PlatformRemittance).one()
        assert row.farmer_amount==Decimal('.67') and row.owner_amount==Decimal('100')
    base=f'/api/v2/bank/billing/{pid}'
    monkeypatch.setattr(service,'india_today',lambda:service.cycle_end(end,'MONTHLY'))
    assert Decimal(api.get(base+'/preview',headers=owner).json()['subscription_due'])==0
    monkeypatch.setattr(service,'india_today',lambda:service.cycle_end(end,'MONTHLY')+timedelta(days=1))
    assert api.get(base+'/preview',headers=owner).json()['subscription_due']=='100.67'
    assert api.post(base+'/export',headers=owner).status_code==409
    result=api.post(base+'/export?subscription_expected=100.67',headers=owner)
    assert result.status_code==200,result.text[:500]
    assert api.post(base+'/export?subscription_expected=100.67',headers=owner).status_code==409
    assert Decimal(api.get(base+'/preview',headers=owner).json()['subscription_due'])==0
    with SessionLocal() as db:
        row=db.query(PlatformRemittance).one(); export=row.export_id
        assert export and not row.paid_at
    auth=api.post('/api/platform/login',json={'identifier':'operator@demo.invalid','password':'test-password-123456789'})
    admin={'Authorization':'Bearer '+auth.json()['access_token']}
    verify=f'/api/platform/dairies/{did}/remittances/{export}/verify'
    assert api.post(verify,headers=owner,json={'amount':'100.67','reference':'UTR12345'}).status_code==401
    assert api.post(verify,headers=admin,json={'amount':'100','reference':'UTR12345'}).status_code==422
    assert api.post(verify,headers=admin,json={'amount':'100.67','reference':'UTR12345'}).status_code==200
    assert api.post(verify,headers=admin,json={'amount':'100.67','reference':'UTR12345'}).status_code==409
    assert api.get('/api/v2/finance/platform-fees/remittances',headers=owner).json()['remittances'][0]['status']=='PAID'


def test_cycle_end(scenario):
    from app.services.platform_remittance import cycle_end
    assert cycle_end(date(2028,2,10),'MONTHLY')==date(2028,2,29)
    assert cycle_end(date(2028,2,10),'YEARLY')==date(2028,12,31)
