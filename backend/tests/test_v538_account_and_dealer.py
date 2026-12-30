"""Direct platform login and atomic dealer payment revisions use synthetic records only."""
from decimal import Decimal as D
from datetime import timedelta
import pytest
from test_platform_finance_v39 import scenario
from test_v533_feed_split import fx513, DAY


def test_direct_platform_login_is_role_scoped_and_audited(scenario):
    api,owner,farmer,did=scenario
    from app.models import PlatformAdministrator, User, AuditLog, DairyMembership, Customer, DairyCenter, CenterCollector, V3FarmerLogin
    from app.database import SessionLocal
    with SessionLocal() as db:
        user=db.query(User).filter_by(email='operator@demo.invalid').one()
        uid=user.id
        db.add(PlatformAdministrator(user_id=uid,active=True));db.commit()
    path=f'/api/platform/dairies/{did}/accounts'
    assert api.get(path,headers=owner).status_code==401
    assert api.post(f'{path}/{uid}/login',headers=owner).status_code==401
    r=api.post('/api/platform/login',json={'identifier':'operator@demo.invalid','password':'test-password-123456789'})
    assert r.status_code==200,r.text
    admin={'Authorization':'Bearer '+r.json()['access_token']}
    assert api.get(path,headers=admin).json()['accounts'][0]['user_id']==uid
    assert api.post(f'{path}/999999/login',headers=admin).status_code==404
    direct=api.post(f'{path}/{uid}/login',headers=admin)
    assert direct.status_code==200,direct.text
    assert 'set-cookie' not in direct.headers
    assert direct.headers['cache-control']=='no-store'
    credentials={'Authorization':'Bearer '+direct.json()['access_token']}
    assert api.get('/api/customers',headers=credentials).status_code==200
    assert api.get(path,headers=credentials).status_code==401
    with SessionLocal() as db:
        profile=db.get(Customer,farmer);profile.phone='9000000001'
        users=[User(name='Test farmer',phone=profile.phone,account_kind='FARMER',password_hash='unused'),
               User(name='Test collector',phone='9000000002',account_kind='COLLECTOR',password_hash='unused')]
        db.add_all(users);db.flush()
        farmer_uid,collector_uid=[x.id for x in users]
        db.add_all([DairyMembership(dairy_id=did,user_id=farmer_uid,role='FARMER'),
                    DairyMembership(dairy_id=did,user_id=collector_uid,role='COLLECTOR'),
                    V3FarmerLogin(dairy_id=did,user_id=farmer_uid,farmer_id=farmer)])
        center=DairyCenter(dairy_id=did,code='SUPPORT',name='Support center')
        db.add(center);db.flush()
        db.add(CenterCollector(dairy_id=did,center_id=center.id,user_id=collector_uid));db.commit()
    delegated=[]
    for target,role in [(farmer_uid,'FARMER'),(collector_uid,'COLLECTOR')]:
        r=api.post(f'{path}/{target}/login',headers=admin)
        assert r.status_code==200,r.text
        bearer={'Authorization':'Bearer '+r.json()['access_token']}
        me=api.get('/api/v3/me',headers=bearer)
        assert me.status_code==200 and me.json()['role']==role and me.json()['user_id']==target,me.text
        assert api.get('/api/customers',headers=bearer).status_code==403
        delegated.append(bearer)
    with SessionLocal() as db:
        assert db.query(AuditLog).filter_by(action='platform_account_login',dairy_id=did).count()==3
        db.query(PlatformAdministrator).filter_by(user_id=uid).one().active=False
        db.commit()
    assert api.get('/api/customers',headers=credentials).status_code==401
    assert all(api.get('/api/v3/me',headers=h).status_code==401 for h in delegated)



def test_dealer_payment_edit_delete_and_retry(fx513):
    from app.services.feed_accounts import create_dealer, accounts
    from app.services.feed_purchase_register import confirm_batch, allocate_dealer_payment, change_dealer_payment
    from app.services.feed_inventory import FeedInventoryError
    from app.routes.feed_inventory import dealer_ledger
    from test_v529_bulk_history import ctx
    from test_v516_purchase_register import line
    db=fx513
    d=create_dealer(db,1,'Test trader',opening_balance=D('0'))
    db.commit()
    confirm_batch(db,1,1,{'idempotency_key':'v538-purchase-first','lines':[line(d.id,day=DAY-timedelta(days=1))]})
    confirm_batch(db,1,1,{'idempotency_key':'v538-purchase-second','lines':[line(d.id,day=DAY)]})
    db.commit()
    allocate_dealer_payment(db,1,1,d.id,{'amount':D('750'),'paid_on':DAY,'method':'UNKNOWN','request_key':'v538-new-payment'})
    db.commit()
    def ledger():
        return dealer_ledger(d.id,DAY,DAY,ctx(),db)
    def snapshot(data):
        return [{'id':r['id'],'amount':D(r['amount']),'date':DAY,'method':r['method']} for r in data['payments']]
    before=ledger()
    assert D(before['dealer']['balance'])==250 and len(before['payments'])==2
    body={'transaction_key':before['payments'][0]['transaction_key'],'expected':snapshot(before),'request_key':'v538-correct-payment','delete':False,'paid_on':DAY,'amount':D('600')}
    result=change_dealer_payment(db,1,1,d.id,body);db.commit()
    assert D(ledger()['dealer']['balance'])==400
    assert change_dealer_payment(db,1,1,d.id,body)==result
    db.commit()
    with pytest.raises(FeedInventoryError):
        change_dealer_payment(db,1,1,d.id,{**body,'request_key':'v538-stale-payment'})
    db.rollback()
    revised=ledger()
    deletion={'transaction_key':revised['payments'][0]['transaction_key'],'expected':snapshot(revised),'request_key':'v538-delete-payment','delete':True,'paid_on':None,'amount':None}
    assert change_dealer_payment(db,1,1,d.id,deletion)=={'deleted':True}
    db.commit()
    assert D(ledger()['dealer']['balance'])==1000 and not ledger()['payments']
    assert change_dealer_payment(db,1,1,d.id,deletion)=={'deleted':True}

    # Deleting a legacy payment must also prevent an old request from creating it again.
    from app.services.feed_accounts import payment
    legacy=payment(db,1,1,d.id,DAY,D('50'),'CASH','v538-old-payment');db.commit()
    data=ledger();change_dealer_payment(db,1,1,d.id,{'transaction_key':'payment-'+str(legacy.id),'expected':snapshot(data),'request_key':'v538-delete-legacy','delete':True,'paid_on':None,'amount':None});db.commit()
    with pytest.raises(FeedInventoryError):
        payment(db,1,1,d.id,DAY,D('50'),'CASH','v538-old-payment')
    db.rollback()
    assert not ledger()['payments']
