"""v431 term validation, full Anamat selection and atomic payroll profile saves."""
from datetime import date
from decimal import Decimal
from uuid import uuid4
from test_v429_production import env


def test_correction_reenters_checking_and_preserves_original_rate(env):
    client, tokens, ids, foreign, _, center, session, _ = env
    from app.models import (Customer, User, MilkRateChart, V3MilkCollection,
                            V3MilkValuation, V3MilkQualityTest, V3Notification, BillingPeriod)
    from app.services.settlements import term_for
    day = date.today()
    with session() as db:
        did = db.get(Customer, ids[0]).dairy_id
        uid = db.query(User).filter_by(email='OWNER@example.invalid').first().id
        chart = MilkRateChart(dairy_id=did, version=1, name='Original',
            milk_type='cow', chart_type='FIXED_RATE', status='RETIRED',
            effective_from=day, fixed_rate=Decimal('40'), created_by=uid)
        db.add(chart); db.flush()
        # A later active chart must not silently reprice a corrected READY row.
        db.add(MilkRateChart(dairy_id=did, version=2, name='New',
            milk_type='cow', chart_type='FIXED_RATE', status='ACTIVE',
            effective_from=day, fixed_rate=Decimal('50'), created_by=uid))
        col = V3MilkCollection(dairy_id=did, center_id=center, farmer_id=ids[0],
            collector_id=uid, collection_date=day, shift='morning', milk_type='cow',
            quantity_litres=Decimal('10'), client_request_id=str(uuid4()),
            state='PRICED', delivery_state='SENT', version=1)
        db.add(col); db.flush()
        q = V3MilkQualityTest(dairy_id=did, collection_id=col.id, tested_by=uid,
            fat=Decimal('4'), snf=Decimal('8.5'))
        db.add(q); db.flush()
        db.add(V3MilkValuation(dairy_id=did, collection_id=col.id, quality_test_id=q.id,
            rate_chart_id=chart.id, rate_per_litre=Decimal('40'), amount=Decimal('400')))
        rid, chartid = col.id, chart.id
        db.commit()
    path=f'/api/v3/owner/term-ledger/milk/{rid}'
    body={'expected_version':1,'litres':'12','fat':'4','snf':'8.5',
          'reason':'Full-term register correction','stage_for_review':True}
    assert client.put(path,headers=tokens['OWNER2'],json=body).status_code==404
    r=client.put(path,headers=tokens['OWNER'],json=body)
    assert r.status_code==200,r.text
    assert r.json()['row']['pending_action']=='EDIT' and r.json()['row']['state']=='SENT' and not r.json()['farmer_notified']
    assert client.put(path,headers=tokens['OWNER'],json=body).status_code==409
    pending=client.get('/api/v3/owner/workflow/pending-entries',headers=tokens['OWNER']).json()
    assert pending['total_pending']==1 and pending['rows'][0]['id']==rid
    with session() as db:
        assert db.query(V3Notification).count()==0
    confirm=client.post('/api/v3/owner/workflow/pending-confirm',headers=tokens['OWNER'],
                        json={'entries':{str(rid):2}})
    assert confirm.status_code==200 and confirm.json()['confirmed_ids']==[rid],confirm.text
    replay=client.post('/api/v3/owner/workflow/pending-confirm',headers=tokens['OWNER'],
                       json={'entries':{str(rid):2}})
    assert replay.json()['confirmed_ids']==[]
    with session() as db:
        actual=db.query(V3MilkValuation).filter_by(collection_id=rid).one()
        assert actual.amount==Decimal('480') and actual.rate_chart_id==chartid
        assert db.get(V3MilkCollection,rid).delivery_state=='SENT'
        assert db.query(V3Notification).count()==1
    # A subsequent correction can also be edited in Checking without repricing
    # against the newer active chart; preview and atomic send must agree.
    with session() as db:
        version=db.get(V3MilkCollection,rid).version
    r=client.put(path,headers=tokens['OWNER'],json={**body,'expected_version':version,'litres':'13'})
    assert r.status_code==200,r.text
    preview=client.post(path+'/preview',headers=tokens['OWNER'],
        json={'expected_version':version+1,'litres':'14','fat':'4','snf':'8.5'})
    assert preview.status_code==200 and Decimal(preview.json()['amount'])==Decimal('560')
    sent=client.post(f'/api/v3/owner/workflow/collections/{rid}/confirm-send',
        headers=tokens['OWNER'],json={'expected_version':version+1,'quantity_litres':'14','fat':'4','snf':'8.5'})
    assert sent.status_code==200,sent.text
    with session() as db:
        actual=db.query(V3MilkValuation).filter_by(collection_id=rid).one()
        assert actual.amount==Decimal('560') and actual.rate_chart_id==chartid
        assert db.query(V3Notification).count()==2
        start,end=term_for(day)
        db.add(BillingPeriod(dairy_id=did,start_date=start,end_date=end,status='FINALIZED'))
        db.commit()
    assert client.put(path,headers=tokens['OWNER'],json={**body,'expected_version':2}).status_code==409


def test_anamat_full_balance_and_existing_partial_draft(env):
    client,tokens,ids,foreign,_,_,session,_=env
    from app.models import Customer, User, AnamatEntry, SettlementCreditDraft
    from app.services.settlements import term_for, SettlementService
    day=date.today(); start,end=term_for(day)
    with session() as db:
        did=db.get(Customer,ids[0]).dairy_id
        uid=db.query(User).filter_by(email='OWNER@example.invalid').first().id
        for fid in ids[:2]:
            db.add(AnamatEntry(dairy_id=did,customer_id=fid,entry_date=day,
                amount=Decimal('88.25'),entry_type='withheld',reference=f'fixture-{fid}',created_by=uid))
        db.commit()
        s=SettlementService(db,did)
        for fid, amount in s.available_anamat(start,end).items():
            f=db.get(Customer,fid)
            assert amount==(Decimal('88.25') if fid in ids[:2] else Decimal('0'))+Decimal(s.customer_preview(f,start,end)['anamat_amount'])
    path='/api/v2/settlement-credits/ANAMAT'
    q=f'?start={start}&end={end}'
    body={'start':str(start),'end':str(end),'rows':[{'farmer_id':ids[0],'value':'10.00'}]}
    assert client.post(path,headers=tokens['OWNER'],json=body).status_code==200  # legacy contract
    rows=client.get(path+q,headers=tokens['OWNER']).json()['rows']
    assert {r['id'] for r in rows}==set(ids[:2])
    assert next(r for r in rows if r['id']==ids[0])['value']=='10.0000'
    assert client.post(path,headers=tokens['OWNER'],json={**body,'full_balance':True}).status_code==409
    full={**body,'full_balance':True,'rows':[{'farmer_id':ids[0],'value':'88.25'}]}
    assert client.post(path,headers=tokens['OWNER'],json=full).status_code==200
    assert client.post(path,headers=tokens['OWNER2'],json=full).status_code==422
    with session() as db:
        assert db.query(SettlementCreditDraft).one().value==Decimal('88.25')
        assert db.query(AnamatEntry).count()==2  # no payout until bill finalization
    assert client.post(path,headers=tokens['OWNER'],json={**full,'rows':[]}).status_code==200
    with session() as db: assert db.query(SettlementCreditDraft).count()==0


def test_worker_bank_and_details_save_atomically(env):
    client,tokens,ids,_,_,center,session,_=env
    from app.models import DairyWorker
    path='/api/v2/payroll/workers'
    bank={'beneficiary_name':'Fixture Worker','account_number':'000123456789',
          'confirm_account_number':'000123456789','ifsc':'SBIN0001234','payment_mode':'NEFT'}
    body={'employee_code':'E01','full_name':'Fixture Worker','role':'WORKER',
          'phone':'9000000123','monthly_salary':'15000','bank_details':bank}
    bad=client.post(path,headers=tokens['OWNER'],json={**body,'bank_details':{**bank,'confirm_account_number':'000123456780'}})
    assert bad.status_code==422
    with session() as db: assert db.query(DairyWorker).count()==0
    r=client.post(path,headers=tokens['OWNER'],json=body)
    assert r.status_code==201,r.text
    wid=r.json()['id']
    worker=client.get(path,headers=tokens['OWNER']).json()['workers'][0]
    assert worker['bank']['masked_account'].endswith('6789') and worker['bank']['configured']
    assert '000123456789' not in str(worker)
    assert client.put(path+f'/{wid}',headers=tokens['OWNER2'],json=body).status_code==404
    assert client.put(path+f'/{wid}',headers=tokens['OWNER'],json={**body,'monthly_salary':'16000','bank_details':None}).status_code==200
    worker=client.get(path,headers=tokens['OWNER']).json()['workers'][0]
    assert worker['monthly_salary']=='16000.00' and worker['bank']['masked_account'].endswith('6789')
    col={**body,'employee_code':'E02','full_name':'Fixture Collector','phone':'9000000124',
         'role':'MILK_COLLECTOR','center_id':center}
    new=client.post('/api/v2/payroll/collector-workers',headers=tokens['OWNER'],json=col)
    assert new.status_code==201,new.text
    with session() as db:
        saved=db.get(DairyWorker,new.json()['id'])
        assert saved.collector_user_id and saved.bank_details_encrypted
        assert '000123456789' not in saved.bank_details_encrypted


def test_anamat_grouped_register_matches_bill_with_current_term_milk(env):
    client, tokens, ids, _, _, center, session, _ = env
    from app.models import (Customer, User, MilkRateChart, V3MilkCollection,
                            V3MilkQualityTest, V3MilkValuation, FarmerMasterProfile,
                            DairyFinancialPolicy)
    from app.services.settlements import term_for, SettlementService
    day = date.today(); start,end=term_for(day)
    with session() as db:
        did=db.get(Customer,ids[0]).dairy_id
        uid=db.query(User).filter_by(email='OWNER@example.invalid').first().id
        db.add(DairyFinancialPolicy(dairy_id=did,version=1,effective_from=start,
            anamat_enabled=True,anamat_rate=Decimal('1'),created_by=uid))
        db.add(FarmerMasterProfile(dairy_id=did,farmer_id=ids[0],
            bachat_per_litre=Decimal('2.005'),financial_effective_from=day))
        chart=MilkRateChart(dairy_id=did,version=1,name='Fixture',milk_type='cow',
            chart_type='FIXED_RATE',status='ACTIVE',effective_from=start,
            fixed_rate=Decimal('40'),created_by=uid)
        db.add(chart);db.flush()
        for fid in ids[:2]:
            for shift in ('morning','evening'):
                col=V3MilkCollection(dairy_id=did,center_id=center,farmer_id=fid,
                    collector_id=uid,collection_date=day,shift=shift,milk_type='cow',
                    quantity_litres=Decimal('1'),client_request_id=str(uuid4()),
                    state='PRICED',delivery_state='SENT',version=1)
                db.add(col);db.flush()
                q=V3MilkQualityTest(dairy_id=did,collection_id=col.id,tested_by=uid,
                    fat=Decimal('4'),snf=Decimal('8.5'))
                db.add(q);db.flush()
                db.add(V3MilkValuation(dairy_id=did,collection_id=col.id,quality_test_id=q.id,
                    rate_chart_id=chart.id,rate_per_litre=Decimal('40'),amount=Decimal('40')))
        db.commit()
        service=SettlementService(db,did)
        amounts={fid:amount for fid,amount in service.available_anamat(start,end).items() if amount>0}
        assert amounts=={ids[0]:Decimal('4.02'),ids[1]:Decimal('2.00')}
        for fid,amount in amounts.items():
            assert amount==Decimal(service.customer_preview(db.get(Customer,fid),start,end)['anamat_amount'])
    register=client.get(f'/api/v2/settlement-credits/ANAMAT?start={start}&end={end}',
        headers=tokens['OWNER'])
    assert register.status_code==200,register.text
    assert {r['id']:Decimal(r['available']) for r in register.json()['rows']}==amounts
