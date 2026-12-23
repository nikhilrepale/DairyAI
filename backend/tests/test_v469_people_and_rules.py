"""The v469 combined form is transactional; old API clients remain supported."""
from datetime import date, timedelta
from decimal import Decimal
from test_v332_staff_rebate_milk import setup  # isolated HTTP fixture
from app.models import Customer, DairyCenter, DairyWorker, CenterCollector, CenterFarmer, FarmerMilkDifference, FarmerLitreGhasara, User


def test_exact_roll_search_with_paging_and_centre_scope(setup):
    client, auth, make, _, _, did = setup
    with make() as db:
        main = db.query(DairyCenter).filter_by(dairy_id=did).one()
        second = DairyCenter(dairy_id=did, code='CC2', name='North')
        db.add(second); db.flush()
        first_id, second_id = main.id, second.id
        for code, center in [('1',main),('10',main),('11',main),('100',main),('1',second)]:
            f=Customer(dairy_id=did,center_id=center.id,code=code,name='Sample '+code,active=True)
            db.add(f);db.flush()
            db.add(CenterFarmer(dairy_id=did,farmer_id=f.id,center_id=center.id))
        db.commit()
    path='/api/v3/owner/farmer-register'
    for q in ('1','१'):
        result=client.get(path,headers=auth,params={'q':q,'compact':True,'limit':1}).json()
        assert result['total']==2 and result['rows'][0]['code']=='1'
        assert result['next_offset']==1
        rest=client.get(path,headers=auth,params={'q':q,'compact':True,'offset':1,'limit':1}).json()
        assert rest['rows'][0]['code']=='1'
    result=client.get(path,headers=auth,params={'q':'1','center_id':second_id,'compact':True}).json()
    assert result['total']==1 and result['rows'][0]['center_id']==second_id
    assert client.get(path,headers=auth,params={'q':'10','center_id':first_id}).json()['total']==1


def test_inline_centre_registration_failure_and_reallocation(setup):
    client,auth,make,fid,_,did=setup
    path='/api/v2/payroll/collector-workers'
    body={'full_name':'Collector Test','phone':'9123456789','monthly_salary':'12000','farmer_id':fid,
          'new_center_name':'New Centre','employee_code':'X1'}
    result=client.post(path,headers=auth,json=body)
    assert result.status_code==201,result.text
    worker=result.json()
    with make() as db:
        assert db.query(DairyCenter).filter_by(dairy_id=did,name='New Centre').count()==1
        assert db.query(DairyWorker).filter_by(id=worker['id']).one().monthly_salary==Decimal('12000')
        original_farmer=db.query(CenterFarmer).filter_by(farmer_id=fid).one().center_id
    # Duplicate worker code fails AFTER new centre/login provisioning; all are rolled back.
    fail=client.post(path,headers=auth,json={**body,'phone':'9234567890','new_center_name':'Orphan Centre'})
    assert fail.status_code==409,fail.text
    with make() as db:
        assert db.query(DairyCenter).filter_by(dairy_id=did,name='Orphan Centre').count()==0
        assert db.query(User).filter_by(phone='9234567890').count()==0
    changed=client.put(path+'/'+str(worker['id']),headers=auth,json={**body,'new_center_name':'Another Centre',
        'collector_user_id':worker['collector_user_id']})
    assert changed.status_code==200,changed.text
    with make() as db:
        assignment=db.query(CenterCollector).filter_by(dairy_id=did,user_id=worker['collector_user_id']).one()
        assert assignment.center_id!=worker['center_id']
        assert db.query(CenterFarmer).filter_by(farmer_id=fid).one().center_id==original_farmer
        assert db.query(DairyWorker).filter_by(id=worker['id']).one().monthly_salary==Decimal('12000')
    # Old API representation still works, and duplicate names reuse a centre.
    assert client.post(path,headers=auth,json={**body,'center_id':worker['center_id']}).status_code==422
    retry=client.put(path+'/'+str(worker['id']),headers=auth,json={**body,'new_center_name':'Another Centre'})
    assert retry.status_code==200,retry.text
    with make() as db:
        assert db.query(DairyCenter).filter_by(dairy_id=did,name='Another Centre').count()==1


def test_rules_save_with_profile_and_atomic_conflict(setup):
    c,auth,make,fid,_,did=setup
    path='/api/v3/owner/farmers/'+str(fid)+'/complete'
    p=c.get('/api/v3/farmer-profiles/'+str(fid),headers=auth).json()
    body={'name':'Updated Farmer','expected_version':p['version'],'bachat_per_litre':'2','milk_category':'COW1',
          'difference':{'per_litre':'0.50'},'ghasara':{'enabled':True,'base_litres':'100','deduction_litres':'1'},
          'auto_financial_effective':True}
    saved=c.put(path,headers=auth,json=body)
    assert saved.status_code==200,saved.text
    with make() as db:
        rule=db.query(FarmerMilkDifference).filter_by(dairy_id=did,customer_id=fid).one()
        effective=rule.effective_from
        assert rule.per_litre==Decimal('0.50')
        assert db.query(FarmerLitreGhasara).filter_by(customer_id=fid).one().deduction_litres==Decimal(1)
    # Duplicate date rejects all changes, including ghasara and contact.
    bad=c.put(path,headers=auth,json={**body,'name':'Must not save','expected_version':saved.json()['version'],
        'difference':{'per_litre':'2','effective_from':str(effective)},
        'ghasara':{'enabled':False,'base_litres':'100','deduction_litres':'0'}})
    assert bad.status_code==409,bad.text
    with make() as db:
        assert db.get(Customer,fid).name=='Updated Farmer'
        assert db.query(FarmerMilkDifference).filter_by(customer_id=fid).count()==1
        assert db.query(FarmerLitreGhasara).filter_by(customer_id=fid).one().deduction_litres==Decimal(1)
    # Next dated version is created automatically rather than overwriting the earlier one.
    good=c.put(path,headers=auth,json={**body,'expected_version':saved.json()['version'],
        'difference':{'per_litre':'0'}})
    assert good.status_code==200,good.text
    with make() as db:
        rows=db.query(FarmerMilkDifference).filter_by(customer_id=fid).order_by(FarmerMilkDifference.effective_from).all()
        assert len(rows)==2 and rows[0].per_litre==Decimal('0.5') and rows[1].per_litre==0
        assert rows[1].effective_from>rows[0].effective_from


def test_owner_only_centre_and_farmer_saved_as_one_transaction(setup):
    c,auth,make,_,_,did=setup
    path='/api/v3/owner/farmers'
    body={'name':'Owner managed farmer','phone':'9345678901','payout_method':'CASH',
          'new_center_name':'Owner centre','milk_category':'COW1','bachat_per_litre':'1',
          'difference':{'per_litre':'0.25'},'auto_financial_effective':True}
    response=c.post(path,headers=auth,json=body)
    assert response.status_code==201,response.text
    farmer=response.json()
    with make() as db:
        center=db.query(DairyCenter).filter_by(dairy_id=did,name='Owner centre').one()
        assert farmer['center_id']==center.id
        assert db.query(CenterFarmer).filter_by(farmer_id=farmer['id']).one().center_id==center.id
        assert db.query(FarmerMilkDifference).filter_by(customer_id=farmer['id']).one().per_litre==Decimal('.25')
    failure=c.post(path,headers=auth,json={**body,'name':'Invalid rule farmer','new_center_name':'Orphan farmer centre',
                                          'difference':{'per_litre':'1','effective_from':'2000-01-01'}})
    assert failure.status_code==409,failure.text
    with make() as db:
        assert db.query(DairyCenter).filter_by(dairy_id=did,name='Orphan farmer centre').count()==0
        assert db.query(Customer).filter_by(dairy_id=did,name='Invalid rule farmer').count()==0


def test_automatic_financial_dates_skip_finalized_period(setup):
    from app.models import BillingPeriod, FarmerMasterProfile
    c,auth,make,fid,_,did=setup
    now=date.today()
    end=now+timedelta(days=2)
    with make() as db:
        db.add(BillingPeriod(dairy_id=did,start_date=now-timedelta(days=5),end_date=end,status='FINALIZED'))
        db.commit()
    path='/api/v3/owner/farmers/'+str(fid)+'/complete'
    p=c.get('/api/v3/farmer-profiles/'+str(fid),headers=auth).json()
    body={'name':'Frozen profile test','expected_version':p['version'],'milk_category':'COW1','bachat_per_litre':'2',
          'difference':{'per_litre':'1'},'auto_financial_effective':True}
    saved=c.put(path,headers=auth,json=body)
    assert saved.status_code==200,saved.text
    with make() as db:
        rule=db.query(FarmerMilkDifference).filter_by(customer_id=fid).one()
        profile=db.query(FarmerMasterProfile).filter_by(farmer_id=fid).one()
        assert rule.effective_from>end and profile.financial_effective_from>end
        assert db.query(BillingPeriod).filter_by(dairy_id=did).one().status=='FINALIZED'
