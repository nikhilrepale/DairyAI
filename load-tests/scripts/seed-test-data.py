"""Create or remove isolated synthetic dairy fixtures in PostgreSQL only."""
import argparse, json, os, sys, uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))
sys.path.insert(0, ROOT)
from sqlalchemy import delete, insert, text
from app.database import SessionLocal, url
from app.models import (Dairy, User, DairyMembership, DairyCenter, CenterCollector, CenterFarmer, AuditLog,
                        Customer, V3FarmerLogin, V3MilkCollection, MilkRateChart,
                        V3MilkQualityTest, V3MilkValuation, V3Notification, V3OutboxEvent,
                        BillingPeriod, CustomerBill, MilkSyncReceipt, ReportJob)
from app.security import hash_password
from app.services.settlements import SettlementService, dec

PREFIX = 'K6TEST'
def safe_target():
    parsed=urlsplit(url)
    if not parsed.scheme.startswith('postgresql') or parsed.path.strip('/') != 'dairyai_load':
        return False
    if parsed.hostname in ('localhost','127.0.0.1','::1'):
        return os.getenv('LOAD_TEST_CONFIRM') == 'LOCAL_TEST_DATABASE_ONLY'
    prod=os.getenv('PRODUCTION_DATABASE_URL','')
    prod_parts=urlsplit(prod)
    same_database=(parsed.hostname,parsed.port,parsed.path)==(prod_parts.hostname,prod_parts.port,prod_parts.path)
    same_host=parsed.hostname==prod_parts.hostname
    return (os.getenv('DAIRYAI_ENV','').lower()=='staging'
            and os.getenv('LOAD_TEST_CONFIRM')=='ISOLATED_STAGING_DATABASE'
            and bool(prod) and prod_parts.scheme.startswith('postgresql') and not same_database and not same_host)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['seed','cleanup'])
    parser.add_argument('--dairies',type=int,choices=(1,3,5,10,20,50),default=10)
    parser.add_argument('--farmers-per-dairy',type=int,default=100)
    parser.add_argument('--days',type=int,default=30)
    args=parser.parse_args()
    if not safe_target(): raise SystemExit('Refusing: use local dairyai_load with LOCAL_TEST_DATABASE_ONLY, or a separate PostgreSQL dairyai_load database with DAIRYAI_ENV=staging, LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE, and PRODUCTION_DATABASE_URL set.')
    password=os.getenv('LOAD_TEST_PASSWORD','')
    if args.action=='seed' and len(password)<12: raise SystemExit('Set LOAD_TEST_PASSWORD to a dedicated password of at least 12 characters.')
    if not 100<=args.farmers_per_dairy<=500: raise SystemExit('--farmers-per-dairy must be 100..500')
    if not 1<=args.days<=365: raise SystemExit('--days must be 1..365')
    with SessionLocal() as db:
        if args.action=='cleanup':
            dairy_ids=[r[0] for r in db.query(Dairy.id).filter(Dairy.dairy_code.like(f'{PREFIX}%')).all()]
            db.execute(delete(ReportJob).where(ReportJob.dairy_id.in_(dairy_ids)))
            db.execute(delete(MilkSyncReceipt).where(MilkSyncReceipt.dairy_id.in_(dairy_ids)))
            db.execute(delete(CustomerBill).where(CustomerBill.dairy_id.in_(dairy_ids)))
            db.execute(delete(BillingPeriod).where(BillingPeriod.dairy_id.in_(dairy_ids)))
            db.execute(delete(AuditLog).where(AuditLog.dairy_id.in_(dairy_ids)))
            db.execute(delete(V3MilkValuation).where(V3MilkValuation.dairy_id.in_(dairy_ids)))
            db.execute(delete(V3MilkQualityTest).where(V3MilkQualityTest.dairy_id.in_(dairy_ids)))
            notification_ids=[r[0] for r in db.query(V3Notification.id).filter(V3Notification.dairy_id.in_(dairy_ids)).all()]
            db.execute(delete(V3OutboxEvent).where(V3OutboxEvent.notification_id.in_(notification_ids)))
            db.execute(delete(V3Notification).where(V3Notification.dairy_id.in_(dairy_ids)))
            db.execute(delete(V3MilkCollection).where(V3MilkCollection.dairy_id.in_(dairy_ids)))
            db.execute(delete(MilkRateChart).where(MilkRateChart.dairy_id.in_(dairy_ids)))
            db.execute(delete(CenterFarmer).where(CenterFarmer.dairy_id.in_(dairy_ids)))
            db.execute(delete(CenterCollector).where(CenterCollector.dairy_id.in_(dairy_ids)))
            db.execute(delete(V3FarmerLogin).where(V3FarmerLogin.dairy_id.in_(dairy_ids)))
            db.execute(delete(DairyMembership).where(DairyMembership.dairy_id.in_(dairy_ids)))
            db.execute(delete(DairyCenter).where(DairyCenter.dairy_id.in_(dairy_ids)))
            db.execute(delete(Customer).where(Customer.dairy_id.in_(dairy_ids)))
            db.execute(delete(Dairy).where(Dairy.id.in_(dairy_ids)))
            db.execute(delete(User).where(User.email.like('k6test-%@example.invalid')))
            db.commit(); print(f'Removed {len(dairy_ids)} synthetic K6TEST dairies.'); return
        if db.query(Dairy.id).filter(Dairy.dairy_code.like(f'{PREFIX}%')).first():
            raise SystemExit('K6TEST fixture already exists; run cleanup on this local test database first.')
        size_before=db.execute(text('SELECT pg_database_size(current_database())')).scalar_one()
        billing_term_count=max(1,min(12,(args.days+29)//30))
        fixtures=[]
        for di in range(1,args.dairies+1):
            code=f'{PREFIX}{di:02d}'; dairy=Dairy(name=f'Synthetic Load Test Dairy {di:02d}',dairy_code=code,preferred_language='en')
            db.add(dairy);db.flush()
            owner=User(name=f'K6 Test Owner {di:02d}',email=f'k6test-owner-{di:02d}@example.invalid',password_hash=hash_password(password),account_kind='OWNER')
            collectors=[User(name=f'K6 Test Collector {di:02d}-{ci}',email=f'k6test-collector-{di:02d}-{ci}@example.invalid',password_hash=hash_password(password),account_kind='COLLECTOR') for ci in (1,2)]
            farmer_user=User(name=f'K6 Test Farmer {di:02d}',email=f'k6test-farmer-{di:02d}@example.invalid',password_hash=hash_password(password),account_kind='FARMER')
            db.add_all([owner,*collectors,farmer_user]);db.flush()
            db.add(DairyMembership(dairy_id=dairy.id,user_id=owner.id,role='OWNER'))
            db.add_all([DairyMembership(dairy_id=dairy.id,user_id=c.id,role='COLLECTOR') for c in collectors])
            db.add(DairyMembership(dairy_id=dairy.id,user_id=farmer_user.id,role='FARMER'))
            center=DairyCenter(dairy_id=dairy.id,code='LOAD',name='Synthetic Load Center');db.add(center);db.flush()
            db.add_all([CenterCollector(dairy_id=dairy.id,center_id=center.id,user_id=c.id) for c in collectors])
            chart=MilkRateChart(dairy_id=dairy.id,version=1,name='Synthetic fixed load-test rate',
                milk_type='cow',chart_type='FIXED_RATE',status='ACTIVE',
                effective_from=date.today()-timedelta(days=args.days),
                fixed_rate=Decimal('25.0000'),created_by=owner.id)
            db.add(chart);db.flush()
            farmers=[Customer(dairy_id=dairy.id,center_id=center.id,code=f'F{n:04d}',name=f'Synthetic Farmer {di:02d}-{n:04d}',phone='',village='TEST DATA') for n in range(1,args.farmers_per_dairy+1)]
            db.add_all(farmers);db.flush()
            db.add_all([CenterFarmer(dairy_id=dairy.id,center_id=center.id,farmer_id=f.id) for f in farmers])
            db.add(V3FarmerLogin(dairy_id=dairy.id,user_id=farmer_user.id,farmer_id=farmers[0].id))
            entries=[]; today=date.today()
            for ix,f in enumerate(farmers):
                for back in range(args.days):
                    for shift in ('morning','evening'):
                        request_id=str(uuid.uuid5(uuid.NAMESPACE_DNS,f'{code}-{f.id}-{back}-{shift}'))
                        collection_date=today-timedelta(days=back)
                        collection_time=datetime.combine(collection_date,datetime.min.time(),tzinfo=timezone.utc).replace(
                            hour=6 if shift=='morning' else 17)
                        entries.append(dict(dairy_id=dairy.id,center_id=center.id,farmer_id=f.id,
                          collector_id=collectors[ix%2].id,collection_date=collection_date,shift=shift,
                          milk_type='cow',quantity_litres=Decimal('8.000'),
                          client_request_id=request_id,state='PRICED',delivery_state='SENT',version=2,
                          created_at=collection_time))
            db.execute(insert(V3MilkCollection),entries)
            request_ids=[item['client_request_id'] for item in entries]
            collections=[]
            # Stay below PostgreSQL's bind-parameter limit for a one-year fixture.
            for start in range(0,len(request_ids),10000):
                collections.extend(db.query(V3MilkCollection.id,V3MilkCollection.client_request_id).filter(
                    V3MilkCollection.dairy_id==dairy.id,
                    V3MilkCollection.client_request_id.in_(request_ids[start:start+10000])).all())
            collection_ids={request_id:collection_id for collection_id,request_id in collections}
            quality_rows=[{'dairy_id':dairy.id,'collection_id':collection_id,
                'fat':Decimal('4.000'),'snf':Decimal('8.500'),'tested_by':owner.id,
                'approved_at':entry_by_request[request_id]['created_at']+timedelta(minutes=30)}
                for collection_id,request_id in collections]
            quality_result=db.execute(insert(V3MilkQualityTest).returning(
                V3MilkQualityTest.id,V3MilkQualityTest.collection_id),quality_rows).all()
            quality_ids={collection_id:quality_id for quality_id,collection_id in quality_result}
            rate=Decimal('25.0000')
            valuation_rows=[{'dairy_id':dairy.id,'collection_id':collection_id,
                'quality_test_id':quality_ids[collection_id],'rate_chart_id':chart.id,
                'rate_per_litre':rate,'amount':(Decimal('8.000')*rate).quantize(Decimal('0.01')),
                'calculated_at':entry_by_request[request_id]['created_at']+timedelta(minutes=30)}
                for collection_id,request_id in collections]
            db.execute(insert(V3MilkValuation),valuation_rows)
            notification_rows=[]
            entry_by_request={item['client_request_id']:item for item in entries}
            for collection_id,request_id in collections:
                entry=entry_by_request[request_id]
                farmer_id=entry['farmer_id'];shift=entry['shift'];quantity=entry['quantity_litres']
                created_at=entry['created_at'];collection_date=entry['collection_date']
                notification_rows.extend([
                    {'dairy_id':dairy.id,'farmer_id':farmer_id,
                     'collection_id':collection_id,'kind':'MILK_COLLECTED','title':'दूध स्वीकारले',
                     'message':f'{shift}: {quantity} L; FAT/SNF तपासणी बाकी','created_at':created_at},
                    {'dairy_id':dairy.id,'farmer_id':farmer_id,
                     'collection_id':collection_id,'kind':'EARNINGS_SENT_V2','title':'दुधाची नोंद पुष्टी झाली',
                     'message':f'{collection_date} · {shift} · {quantity} L | FAT 4.000 | SNF 8.500 | ₹200.00',
                     'created_at':created_at+timedelta(minutes=30)},
                ])
            notification_result=db.execute(insert(V3Notification).returning(
                V3Notification.id,V3Notification.kind,V3Notification.created_at),notification_rows).all()
            outbox_rows=[{'dairy_id':dairy.id,'notification_id':notice.id,
                          'event_type':notice.kind,'created_at':notice.created_at,
                          'delivered_at':notice.created_at+timedelta(minutes=1),'attempts':1}
                         for notice in notification_result]
            db.execute(insert(V3OutboxEvent),outbox_rows)
            audit_rows=[]
            for collection_id,request_id in collections:
                entry=entry_by_request[request_id]
                approved_at=entry['created_at']+timedelta(minutes=30)
                audit_rows.extend([
                    {'dairy_id':dairy.id,'user_id':owner.id,'action':'v3_quality_prepared',
                     'entity_type':'v3_milk_collection','entity_id':str(collection_id),
                     'details':{'previous':{'litres':str(entry['quantity_litres']),'fat':None,'snf':None,'amount':None},
                                'new':{'litres':str(entry['quantity_litres']),'fat':'4.000','snf':'8.500','amount':'200.00'},
                                'sent_correction':False,'reason':''},'created_at':approved_at},
                    {'dairy_id':dairy.id,'user_id':owner.id,'action':'v3_confirmed_and_sent',
                     'entity_type':'v3_milk_collection','entity_id':str(collection_id),
                     'details':{'amount':'200.00','revision':2},'created_at':approved_at+timedelta(seconds=1)},
                ])
            db.execute(insert(AuditLog),audit_rows)
            oldest=today-timedelta(days=args.days-1)
            period_ids=[]
            for term_ix in range(billing_term_count):
                term_start=oldest+timedelta(days=(args.days*term_ix)//billing_term_count)
                term_end=oldest+timedelta(days=(args.days*(term_ix+1))//billing_term_count-1)
                finalized_at=datetime.combine(term_end,datetime.min.time(),tzinfo=timezone.utc).replace(hour=23,minute=59)
                period=BillingPeriod(dairy_id=dairy.id,start_date=term_start,end_date=term_end,
                    status='FINALIZED',finalized_at=finalized_at,created_at=finalized_at)
                db.add(period);db.flush();period_ids.append(period.id)
                preview=SettlementService(db,dairy.id).term_preview(term_start,term_end)
                bill_rows=[]
                for bill in preview['bills']:
                    if not bill['has_activity']:
                        continue
                    bill_rows.append(CustomerBill(dairy_id=dairy.id,customer_id=bill['customer_id'],
                        period_id=period.id,milk_amount=dec(bill['milk_amount']),
                        feed_amount=dec(bill['feed_amount']),
                        advance_principal=dec(bill['advance_principal']),
                        advance_interest=dec(bill['advance_interest']),
                        anamat_amount=dec(bill['anamat_amount']),payable=dec(bill['payable']),
                        snapshot=bill,created_by=owner.id,created_at=finalized_at))
                db.add_all(bill_rows)
                db.add(AuditLog(dairy_id=dairy.id,user_id=owner.id,action='bills_finalized',
                    entity_type='billing_period',entity_id=str(period.id),
                    details={'start':str(term_start),'end':str(term_end),'count':len(bill_rows),
                             'cash_assumed_settled_count':0,'cash_assumed_settled_total':'0.00'},
                    created_at=finalized_at))
            fixtures.append({'dairy_code':code,'dairy_id':dairy.id,'center_id':center.id,
              'owner_email':owner.email,'collector_emails':[c.email for c in collectors],
              'farmer_email':farmer_user.email,'farmer_id':farmers[0].id,'billing_period_id':period_ids[-1],
              'billing_period_ids':period_ids,
              'farmer_ids':[f.id for f in farmers]})
        db.commit()
        target=os.path.join(os.path.dirname(__file__),'fixtures.local.json')
        with open(target,'w',encoding='utf-8') as fp: json.dump({'synthetic':True,'days':args.days,'dairies':fixtures},fp,indent=2)
        row_count=args.dairies*args.farmers_per_dairy*2*args.days
        print(f'Created {args.dairies} synthetic dairies, {args.dairies*args.farmers_per_dairy:,} farmers, {args.dairies*2:,} collectors, {row_count:,} milk rows, {row_count:,} quality tests, {row_count:,} valuations, {row_count*2:,} notifications, {row_count*2:,} outbox events, {row_count*2+args.dairies*billing_term_count:,} audit logs, and {args.dairies*billing_term_count:,} billing periods.')
        size_bytes=db.execute(text('SELECT pg_database_size(current_database())')).scalar_one()
        print(f'PostgreSQL database size after seed: {size_bytes:,} bytes ({size_bytes/1024/1024:.1f} MiB).')
        largest=db.execute(text("""SELECT relname, pg_total_relation_size(relid)
            FROM pg_stat_user_tables ORDER BY pg_total_relation_size(relid) DESC LIMIT 5""")).all()
        for table_name,table_bytes in largest:
            print(f'  {table_name}: {table_bytes:,} bytes ({table_bytes/1024/1024:.1f} MiB including indexes)')
        print(f'Approximate database growth for this fixture: {size_bytes-size_before:,} bytes ({(size_bytes-size_before)/1024/1024:.1f} MiB).')
        print(f'Fixture IDs saved to {target}; password is not stored.')

if __name__=='__main__': main()
