from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from test_v381_billing_v3_reconciliation import fx, v3, START, END
from test_v332_staff_rebate_milk import setup
from app.models import (AnamatEntry, Customer, CustomerBill, BillingPeriod, SettlementCreditDraft,
                        DairyCenter, MilkRateChart, V3Notification, V3MilkCollection, MilkDispatch)
from app.routes.experience import (bill_preview, finalize_billing, DateRange, AnamatReviewIn,
                                   review_anamat_distribution)


def test_partial_settlement_is_readable_and_resolution_is_atomic(fx):
    db,ctx,farmer=fx
    second=Customer(dairy_id=ctx.dairy.id,code='4',name='Other farmer',payout_method='CASH')
    db.add(second);db.flush()
    v3(db,ctx,farmer);v3(db,ctx,second)
    db.add(AnamatEntry(dairy_id=ctx.dairy.id,customer_id=farmer.id,entry_date=START,
                       amount=800,entry_type='deposit',reference='seeded-anamat',created_by=ctx.user.id))
    draft=SettlementCreditDraft(dairy_id=ctx.dairy.id,customer_id=farmer.id,start_date=START,end_date=END,
        kind='ANAMAT',value=1000,created_by=ctx.user.id)
    db.add(draft);db.commit()
    preview=bill_preview(ctx,START,END,db)
    assert preview['totals_partial'] and [b['customer_id'] for b in preview['bills']]==[second.id]
    assert preview['totals']['payable']=='410.00'
    issue=preview['settlement_issues'][0]
    assert (issue['kind'],issue['requested'],issue['available'],issue['shortfall'])==('ANAMAT_SHORTFALL','1000.00','800.00','200.00')
    assert bill_preview(ctx,START,END,db,summary=True)['settlement_issues']==[issue]
    with pytest.raises(HTTPException) as err:finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert err.value.status_code==409 and db.query(CustomerBill).count()==0 and db.query(BillingPeriod).count()==0
    with pytest.raises(HTTPException):review_anamat_distribution(AnamatReviewIn(start=START,end=END,customer_id=farmer.id,expected_value=999,value=800),ctx,db)
    with pytest.raises(HTTPException):review_anamat_distribution(AnamatReviewIn(start=START,end=END,customer_id=farmer.id,expected_value=1000,value=801),ctx,db)
    review_anamat_distribution(AnamatReviewIn(start=START,end=END,customer_id=farmer.id,expected_value=1000,value=800),ctx,db)
    good=bill_preview(ctx,START,END,db)
    assert not good['totals_partial'] and len(good['bills'])==2
    finalize_billing(DateRange(start=START,end=END),ctx,db)
    assert finalize_billing(DateRange(start=START,end=END),ctx,db)['already_finalized']
    assert db.query(CustomerBill).count()==2 and db.query(AnamatEntry).count()==2
    assert sum(r.amount for r in db.query(AnamatEntry).all())==0


def test_new_review_mode_and_legacy_replay(setup):
    c,auth,make,fid,uid,did=setup
    with make() as db:
        center=db.query(DairyCenter).one().id
        db.add(MilkRateChart(dairy_id=did,version=1,name='Simple',milk_type='cow',chart_type='FIXED_RATE',status='ACTIVE',effective_from=date(2025,1,1),fixed_rate=50,match_policy='EXACT_MATCH',created_by=uid));db.commit()
    url='/api/v3/owner/workflow/manual/batch'
    body=dict(roll='101',center_id=center,expected_farmer_id=fid,milk_type='cow',collection_date='2025-10-12',shift='morning',quantity_litres='8.5',fat='3.5',snf='8.5',client_request_id=str(uuid4()),offline_replay=True,payload_schema_version=2,submission_mode='REVIEW')
    def submit(b):
        r=c.post(url,headers=auth,json={'entries':[b]});assert r.status_code==200,r.text;return r.json()['results'][0]
    one=submit(body)['record'];assert one['stage']=='READY'
    assert submit(body)['record']['created'] is False
    assert submit({**body,'payload_schema_version':1,'submission_mode':None})['state']=='conflict'
    with make() as db:assert db.query(V3Notification).filter_by(collection_id=one['id']).count()==0
    correction=dict(expected_version=one['version'],litres='9.0',fat='3.5',snf='8.5',reason='Correction',preserve_pending=True)
    res=c.put(f"/api/v3/owner/term-ledger/milk/{one['id']}",headers=auth,json=correction)
    assert res.status_code==200,res.text;assert not res.json()['farmer_notified']
    pending=c.get('/api/v3/owner/workflow/pending-entries',headers=auth).json();row=next(r for r in pending['rows'] if r['id']==one['id'])
    send='/api/v3/owner/workflow/pending-confirm';request={'entries':{str(one['id']):row['version']}}
    assert c.post(send,headers=auth,json=request).json()['confirmed_ids']==[one['id']]
    assert c.post(send,headers=auth,json=request).json()['confirmed_ids']==[]
    with make() as db:assert db.query(V3Notification).filter_by(collection_id=one['id']).count()==1
    res=c.put(f"/api/v3/owner/term-ledger/milk/{one['id']}",headers=auth,json={**correction,'expected_version':row['version'],'litres':'10.0'})
    assert res.status_code==200,res.text;assert res.json()['farmer_notified']
    legacy={**body,'client_request_id':str(uuid4()),'shift':'evening','payload_schema_version':1,'submission_mode':None}
    old=submit(legacy)['record'];assert old['stage']=='SENT';assert not submit(legacy)['record']['created']
    with make() as db:assert db.query(V3Notification).filter_by(collection_id=one['id']).count()==2


def test_owner_open_term_sale_and_finalized_guard(setup,monkeypatch):
    c,auth,make,fid,uid,did=setup
    day=date(2026,12,23);monkeypatch.setattr('app.services.platform_remittance.india_today',lambda:day)
    with make() as db:
        for d in (day,day-timedelta(days=1)):
            db.add(MilkDispatch(dairy_id=did,dispatch_date=d,buyer='Buyer',litres=10,amount=400,approval_status='APPROVED'))
        db.commit();today,old=[r.id for r in db.query(MilkDispatch).order_by(MilkDispatch.id)]
    body={'dispatch_date':str(day),'shift':'morning','milk_type':'cow','buyer':'Buyer','litres':'10','fat':'3.5','snf':'8.5','expected_version':1,'expected_chart_id':1}
    assert c.put(f'/api/v2/milk-sales/{old}',headers=auth,json=body).status_code==409
    assert c.put(f'/api/v2/milk-sales/{today}',headers=auth,json={**body,'dispatch_date':str(day-timedelta(days=1))}).status_code==409
    assert c.delete(f'/api/v2/milk-sales/{old}?expected_version=1',headers=auth).status_code==200
    from app.models import BillingPeriod
    with make() as db:
        db.add(BillingPeriod(dairy_id=did,start_date=day,end_date=day,status='FINALIZED'))
        db.commit()
    assert c.delete(f'/api/v2/milk-sales/{today}?expected_version=1',headers=auth).status_code==409
    # Idempotent cancel of an already voided open-period entry.
    assert c.delete(f'/api/v2/milk-sales/{old}?expected_version=1',headers=auth).status_code==200


def test_saved_bank_directory_reference_validated_and_reused(setup):
    c,auth,make,fid,uid,did=setup
    with make() as db:center=db.query(DairyCenter).one().id
    bank=dict(beneficiary_name='Test Owner',account_number='000011112222',confirm_account_number='000011112222',bank_name='State Bank of India',branch_name='Satral',ifsc='SBIN0001234',account_type='SAVINGS')
    path='/api/v3/owner/farmers'
    base=dict(center_id=center,name='New Farmer',phone='9876543210',payout_method='BANK',milk_category='COW1',bachat_per_litre='0',bank_details=bank)
    one=c.post(path,headers=auth,json=base);assert one.status_code==201,one.text
    directory=c.get('/api/v3/banks/directory',headers=auth).json();assert directory['branches']==[{k:bank[k] for k in ('bank_name','branch_name','ifsc')}]
    assert '000011112222' not in str(directory)
    selected={**bank,'saved_branch_ifsc':bank['ifsc']}
    bad=c.post(path,headers=auth,json={**base,'phone':'9876543211','bank_details':{**selected,'branch_name':'Wrong branch'}})
    assert bad.status_code==409,bad.text
    good=c.post(path,headers=auth,json={**base,'phone':'9876543211','bank_details':selected})
    assert good.status_code==201,good.text
    assert c.get('/api/v3/banks/directory',headers=auth).json()==directory


def test_backfill_missing_directory_without_overwriting_or_exposing_accounts(setup):
    from app.services.banking import encrypt_details
    from app.services.bank_branches import backfill_saved_branches
    from app.models import DairyBankBranch
    c,auth,make,fid,uid,did=setup
    with make() as db:
        farmer=db.get(Customer,fid);farmer.bank_details_encrypted=encrypt_details({'bank_name':'Legacy bank','branch_name':'Village','ifsc':'LEGA0001234','account_number':'000123456789'})
        db.commit()
        dry=backfill_saved_branches(db,did);assert dry['eligible']==1 and dry['inserted']==0
        assert db.query(DairyBankBranch).count()==0
        out=backfill_saved_branches(db,did,apply=True);db.commit();assert out['inserted']==1
        assert backfill_saved_branches(db,did,apply=True)['inserted']==0
        branch=db.query(DairyBankBranch).one();assert branch.bank_name=='Legacy bank' and branch.ifsc=='LEGA0001234'
        assert farmer.bank_details_encrypted


def test_v540_shared_catalog_selection_learned_locally(setup):
    from app.services.bank_catalog import import_catalog
    c,auth,make,fid,uid,did=setup
    record={'bank_name':'Bank of Maharashtra','branch_name':'Test Village','ifsc':'MAHB0005432'}
    with make() as db:
        center=db.query(DairyCenter).one().id
        import_catalog(db,[record],'Synthetic verified source')
        db.commit()
    got=c.get('/api/v3/banks/catalog?q=Maharashtra+Test',headers=auth)
    assert got.status_code==200 and got.json()['branches']==[record]
    assert c.get('/api/v3/banks/directory',headers=auth).json()['branches']==[]
    bank={**record,'beneficiary_name':'New Farmer','account_number':'000011112222',
          'confirm_account_number':'000011112222','saved_branch_ifsc':record['ifsc']}
    base=dict(center_id=center,name='New Farmer',phone='9876543210',payout_method='BANK',milk_category='COW1',bachat_per_litre='0')
    bad=c.post('/api/v3/owner/farmers',headers=auth,json={**base,'bank_details':{**bank,'branch_name':'Wrong'}})
    assert bad.status_code==409,bad.text
    created=c.post('/api/v3/owner/farmers',headers=auth,json={**base,'bank_details':bank})
    assert created.status_code==201,created.text
    directory=c.get('/api/v3/banks/directory',headers=auth).json()
    assert directory['branches']==[record] and '000011112222' not in str(directory)
