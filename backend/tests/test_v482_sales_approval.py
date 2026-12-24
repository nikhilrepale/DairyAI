from datetime import date
from decimal import Decimal as D
from uuid import uuid4

from test_v332_staff_rebate_milk import setup
from test_v449_milk_sales import chart
from app.models import (DairyCenter, CenterCollector, User, DairyMembership, MilkDispatch,
                        ScanBatch, ScanRow, V3MilkCollection, V3MilkQualityTest, V3MilkValuation)
from app.security import create_access_token
from app.services.bill_presentation import bill_breakdown
from app.services.owner_milk_sales import daily_owner_summary


DAY='2026-12-24'


def test_collector_owner_gate_review_and_weighted_quality(setup, monkeypatch):
    client, auth, make, fid, uid, did=setup
    sale_chart=chart(client,auth,'SALE','45')
    purchase_chart=chart(client,auth,'PURCHASE','40')
    monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:date.fromisoformat(DAY))
    with make() as db:
        center=db.query(DairyCenter).filter_by(dairy_id=did).one()
        tokens=[]
        for i in range(2):
            user=User(name='Collector '+str(i),email=f'collector{i}@test.invalid',password_hash='fake',active=True)
            db.add(user);db.flush()
            db.add(DairyMembership(dairy_id=did,user_id=user.id,role='COLLECTOR',active=True))
            db.add(CenterCollector(dairy_id=did,center_id=center.id,user_id=user.id))
            tokens.append({'Authorization':'Bearer '+create_access_token(user.id,did,password_hash=user.password_hash)})
        db.commit()
    collector, other=tokens
    path='/api/v3/collector/milk-sales'
    body=dict(dispatch_date=DAY,shift='morning',milk_type='cow',buyer='Test buyer',litres='40',fat='3.5',snf='8.5')
    res=client.post(path+'/preview',headers=collector,json=body)
    assert res.status_code==200,res.text
    request={**body,'expected_chart_id':sale_chart,'request_id':str(uuid4())}
    created=client.post(path,headers=collector,json=request)
    assert created.status_code==201,created.text
    item=created.json();sid=item['id'];assert item['approval_status']=='PENDING'
    assert client.post(path,headers=collector,json=request).json()['id']==sid
    assert client.get(path,headers=other,params={'day':DAY}).json()['rows']==[]
    assert client.put(path+'/'+str(sid),headers=other,json={**body,'expected_chart_id':sale_chart,'expected_version':1}).status_code==404
    review='/api/v2/milk-sales/'+str(sid)+'/review'
    assert client.post(review,headers=collector,json={'expected_version':1,'decision':'APPROVED'}).status_code==403
    def summary():
        res=client.get('/api/v2/owner-summary',headers=auth,params={'day':DAY})
        assert res.status_code==200,res.text
        return res.json()
    p=summary();assert D(p['outgoing_amount'])==0 and p['pending_sales_count']==1 and p['milk_margin'] is None
    returned=client.post(review,headers=auth,json={'expected_version':1,'decision':'RETURNED','note':'Check litres'}).json()
    assert returned['approval_status']=='RETURNED' and returned['version']==2
    changed=client.put(path+'/'+str(sid),headers=collector,json={**body,'expected_chart_id':sale_chart,'expected_version':2}).json()
    assert changed['approval_status']=='PENDING' and changed['version']==3
    assert client.post(review,headers=auth,json={'expected_version':2,'decision':'APPROVED'}).status_code==409
    approved=client.post(review,headers=auth,json={'expected_version':3,'decision':'APPROVED'})
    assert approved.status_code==200,approved.text
    assert approved.json()['approval_status']=='APPROVED'
    assert client.delete(path+'/'+str(sid),headers=collector,params={'expected_version':4}).status_code==409
    assert summary()['milk_margin'] is None  # sales alone cannot create profit
    with make() as db:
        d=date.fromisoformat(DAY); batch=ScanBatch(dairy_id=did,kind='milk');db.add(batch);db.flush()
        db.add(ScanRow(dairy_id=did,batch_id=batch.id,customer_id=fid,approved=True,
            collection_date=d,session='morning',milk_type='cow',quantity=10,calculated_amount=400,fat=3.0,snf=8.0))
        # Another approved but not yet sent collection. Frozen quality exists;
        # it must stay out of the dashboard until the existing owner Send.
        from app.models import Customer
        second=Customer(dairy_id=did,code='SECOND',name='Second',active=True);db.add(second);db.flush()
        row=V3MilkCollection(dairy_id=did,farmer_id=second.id,collector_id=uid,
             collection_date=d,shift='morning',milk_type='cow',quantity_litres=30,
             client_request_id=str(uuid4()),state='PRICED',delivery_state='READY')
        db.add(row);db.flush()
        test=V3MilkQualityTest(dairy_id=did,collection_id=row.id,fat=D('4.0'),snf=D('9.0'),tested_by=uid)
        db.add(test);db.flush()
        db.add(V3MilkValuation(dairy_id=did,collection_id=row.id,quality_test_id=test.id,rate_chart_id=purchase_chart,
            rate_per_litre=40,amount=1200));db.commit();rid=row.id
    p=summary();assert D(p['incoming_litres'])==10 and p['milk_margin'] is None and p['pending_purchase_count']==1
    with make() as db:
        db.get(V3MilkCollection,rid).delivery_state='SENT';db.commit()
    p=summary()
    assert p['milk_approval_complete'] and D(p['milk_margin'])==200
    assert D(p['incoming_fat'])==D('3.75') and D(p['incoming_snf'])==D('8.75')
    assert D(p['outgoing_fat'])==D('3.5') and D(p['outgoing_snf'])==D('8.5')
    # A new correction to the same sale revokes approval, immediately hiding margin.
    res=client.put('/api/v2/milk-sales/'+str(sid),headers=auth,json={**body,'litres':'39','expected_version':4,'expected_chart_id':sale_chart})
    assert res.status_code==200,res.text
    p=summary();assert p['milk_margin'] is None and D(p['outgoing_litres'])==0
    report=client.get('/api/v2/reports',headers=auth,params={'start':DAY,'end':DAY}).json()
    assert report['milk_margin'] is None and report['estimated_surplus'] is None


def test_frozen_bakshis_bill_notes_are_not_new_credits():
    b={'milk_lines':[{'litres':'10','bakshis_mode':'IMMEDIATE','bakshis_rate':'1.50'},
                     {'litres':'30','bakshis_mode':'DEFERRED','bakshis_rate':'1.50'}],
       'milk_amount':'1695','anamat_amount':'60','total_earnings':'1695','total_deductions':'60','payable':'1635'}
    r=bill_breakdown(b)
    assert '₹15.00' in r['bakshis_notes'][0] and 'वेगळी जमा नाही' in r['bakshis_notes'][0]
    assert '30 लि.' in r['bakshis_notes'][1] and 'दिवाळीला' in r['bakshis_notes'][1]
    assert r['credit_detail_difference']=='0' and r['deduction_detail_difference']=='0'
    assert r['payable']=='1635'
    assert not bill_breakdown({'milk_lines':[{'litres':'10'}]})['bakshis_notes']

def test_sale_chart_repricing_requires_fresh_approval(setup):
    client, auth, make, fid, uid, did=setup
    active=chart(client,auth,'SALE','45')
    created=client.post('/api/v2/milk-sales',headers=auth,json=dict(dispatch_date=DAY,shift='morning',
        milk_type='cow',buyer='Test buyer',litres='10',fat='3.5',snf='8.5',
        expected_chart_id=active,request_id=str(uuid4())))
    assert created.status_code==201,created.text
    sid=created.json()['id']
    review=f'/api/v2/milk-sales/{sid}/review'
    assert client.post(review,headers=auth,json={'expected_version':1,'decision':'APPROVED'}).status_code==200
    response=client.put('/api/rate-charts/current',headers=auth,json=dict(name='New sale rate',
        milk_type='cow',purpose='SALE',effective_from=DAY,chart_type='FAT_SNF_MATRIX',
        match_policy='EXACT_MATCH',expected_active_id=active,reprice_term=True,
        entries=[{'fat_value':'3.5','snf_value':'8.5','rate':'50'}]))
    assert response.status_code==200,response.text
    with make() as db:
        sale=db.get(MilkDispatch,sid)
        assert sale.approval_status=='PENDING' and sale.approved_by is None and sale.approved_at is None
        assert D(sale.amount)==500 and sale.version==3
    summary=client.get('/api/v2/owner-summary',headers=auth,params={'day':DAY}).json()
    assert D(summary['outgoing_amount'])==0 and summary['pending_sales_count']==1
    assert client.post(review,headers=auth,json={'expected_version':2,'decision':'APPROVED'}).status_code==409
    assert client.post(review,headers=auth,json={'expected_version':3,'decision':'APPROVED'}).status_code==200


def test_farmer_register_filters_latest_bakshis_preference(setup):
    client, auth, make, fid, uid, did=setup
    from app.models import Customer, FarmerBakshisRule
    with make() as db:
        other=db.query(Customer).filter(Customer.dairy_id==did,Customer.id!=fid).one()
        db.add_all([
            FarmerBakshisRule(dairy_id=did,farmer_id=fid,effective_from=date(2026,12,1),mode='IMMEDIATE'),
            FarmerBakshisRule(dairy_id=did,farmer_id=fid,effective_from=date(2027,1,1),mode='DEFERRED'),
            FarmerBakshisRule(dairy_id=did,farmer_id=other.id,effective_from=date(2026,12,1),mode='IMMEDIATE')])
        db.add(Customer(dairy_id=did,code='103',name='No bonus preference',active=True))
        db.commit()
    path='/api/v3/owner/farmer-register'
    for mode in ('IMMEDIATE','DEFERRED','NONE'):
        res=client.get(path,headers=auth,params={'compact':True,'bakshis_mode':mode})
        assert res.status_code==200,res.text
        rows=res.json()['rows']
        assert res.json()['total']==len(rows)==1
        assert rows[0]['bakshis_mode']==mode
        if mode=='DEFERRED':
            assert rows[0]['id']==fid and rows[0]['bakshis_effective_from']=='2027-01-01'
