"""V3.34: collector, centre and monthly payroll must be provisioned atomically."""
from test_v332_staff_rebate_milk import setup  # noqa: F401 - isolated tenant fixture
from app.models import (DairyWorker, CenterCollector, DairyMembership, User, LedgerEntry)


def new_collector(farmer_id, *, code='W-101', phone='9123456789', center_id=1):
    return {'employee_code':code,'full_name':'Sampada Jadhav', 'role':'MILK_COLLECTOR',
            'phone':phone, 'farmer_id':farmer_id, 'collector_user_id':None,
            'monthly_salary':'13500.00', 'center_id':center_id, 'active':True}


def test_register_collector_as_salaried_farmer_with_center_in_one_commit(setup):
    c,auth,session,fid,owner_id,did=setup
    with session() as db:
        from app.models import DairyCenter
        center=db.query(DairyCenter).filter_by(dairy_id=did).one()
        center_id=center.id
    body=new_collector(fid,center_id=center_id)
    r=c.post('/api/v2/payroll/collector-workers',headers=auth,json=body)
    assert r.status_code==201,r.text
    result=r.json(); assert result['collector_user_id']>0 and result['center_id']==center_id
    with session() as db:
        worker=db.query(DairyWorker).filter_by(dairy_id=did).one()
        member=db.query(DairyMembership).filter_by(dairy_id=did,user_id=result['collector_user_id']).one()
        assign=db.query(CenterCollector).filter_by(dairy_id=did,user_id=result['collector_user_id']).one()
        assert worker.farmer_id==fid and str(worker.monthly_salary)=='13500.00'
        assert worker.collector_user_id==result['collector_user_id']
        assert member.role=='COLLECTOR' and assign.center_id==center_id
        assert db.query(LedgerEntry).filter_by(dairy_id=did,customer_id=fid).count()==0
    listing=c.get('/api/v2/payroll/workers',headers=auth)
    assert listing.status_code==200
    assert listing.json()['workers'][0]['farmer_id']==fid


def test_collector_create_error_rolls_back_login_and_assignment(setup):
    c,auth,session,fid,*_=setup
    center=c.get('/api/v3/centers',headers=auth).json()['centers'][0]['id']
    assert c.post('/api/v2/payroll/collector-workers',headers=auth,
                  json=new_collector(fid,center_id=center)).status_code==201
    # A duplicate worker code should roll back creation of a *new* User.
    bad=c.post('/api/v2/payroll/collector-workers',headers=auth,
               json=new_collector(fid,code='W-101',phone='9234567890',center_id=center))
    assert bad.status_code==409,bad.text
    with session() as db:
        assert db.query(User).filter_by(phone='9234567890').count()==0
        assert db.query(DairyWorker).count()==1
        assert db.query(CenterCollector).count()==1


def test_change_collector_center_and_wage_in_one_update(setup):
    c,auth,session,fid,*_=setup
    old=c.get('/api/v3/centers',headers=auth).json()['centers'][0]['id']
    created=c.post('/api/v2/payroll/collector-workers',headers=auth,
                   json=new_collector(fid,center_id=old)).json()
    other=c.post('/api/v3/centers',headers=auth,json={'code':'CC2','name':'Branch Two'})
    assert other.status_code==201,other.text
    new_id=other.json()['id']
    body=new_collector(fid,center_id=new_id);body['monthly_salary']='15200.00'
    r=c.put(f"/api/v2/payroll/collector-workers/{created['id']}",headers=auth,json=body)
    assert r.status_code==200,r.text
    with session() as db:
        assert db.query(CenterCollector).filter_by(user_id=created['collector_user_id']).one().center_id==new_id
        assert str(db.query(DairyWorker).one().monthly_salary)=='15200.00'


def test_same_phone_roles_do_not_take_over_other_account_or_double_link_collector(setup):
    c,auth,session,fid,*_=setup
    center=c.get('/api/v3/centers',headers=auth).json()['centers'][0]['id']
    with session() as db:
        dairy_id=db.query(DairyMembership).filter_by(role='OWNER').first().dairy_id
        old_user=User(name='Farmer login',phone='9345678901',account_kind='FARMER',password_hash='test',active=True)
        db.add(old_user);db.flush();old_id=old_user.id
        db.add(DairyMembership(dairy_id=dairy_id,user_id=old_id,role='FARMER',active=True));db.commit()
    body=new_collector(fid,phone='9345678901',center_id=center)
    invalid=c.post('/api/v2/payroll/collector-workers',headers=auth,
                   json={**body,'collector_user_id':old_id})
    assert invalid.status_code==409
    created=c.post('/api/v2/payroll/collector-workers',headers=auth,json=body)
    assert created.status_code==201,created.text
    new_id=created.json()['collector_user_id']
    assert new_id!=old_id
    with session() as db:
        assert db.get(User,old_id).password_hash=='test'
        assert db.get(User,old_id).account_kind=='FARMER'
        assert db.get(User,new_id).account_kind=='COLLECTOR'
        assert db.query(DairyMembership).filter_by(user_id=old_id,dairy_id=dairy_id,role='FARMER',active=True).count()==1
    second=c.post('/api/v2/payroll/collector-workers',headers=auth,
                  json={**body,'employee_code':'W-102'})
    assert second.status_code==409
