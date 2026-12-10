"""Create or remove the isolated 10-dairy synthetic fixture in local PostgreSQL only."""
import argparse, json, os, sys, uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'backend'))
sys.path.insert(0, ROOT)
from sqlalchemy import delete, insert
from app.database import SessionLocal, url
from app.models import (Dairy, User, DairyMembership, DairyCenter, CenterCollector, CenterFarmer,
                        Customer, V3FarmerLogin, V3MilkCollection, MilkRateChart,
                        V3MilkQualityTest, V3MilkValuation, V3Notification, V3OutboxEvent,
                        BillingPeriod, CustomerBill)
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
    parser.add_argument('--days',type=int,default=30)
    args=parser.parse_args()
    if not safe_target(): raise SystemExit('Refusing: use local dairyai_load with LOCAL_TEST_DATABASE_ONLY, or a separate PostgreSQL dairyai_load database with DAIRYAI_ENV=staging, LOAD_TEST_CONFIRM=ISOLATED_STAGING_DATABASE, and PRODUCTION_DATABASE_URL set.')
    password=os.getenv('LOAD_TEST_PASSWORD','')
    if args.action=='seed' and len(password)<12: raise SystemExit('Set LOAD_TEST_PASSWORD to a dedicated password of at least 12 characters.')
    if not 1<=args.days<=90: raise SystemExit('--days must be 1..90')
    with SessionLocal() as db:
        if args.action=='cleanup':
            dairy_ids=[r[0] for r in db.query(Dairy.id).filter(Dairy.dairy_code.like(f'{PREFIX}%')).all()]
            db.execute(delete(CustomerBill).where(CustomerBill.dairy_id.in_(dairy_ids)))
            db.execute(delete(BillingPeriod).where(BillingPeriod.dairy_id.in_(dairy_ids)))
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
        fixtures=[]
        for di in range(1,11):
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
            farmers=[Customer(dairy_id=dairy.id,center_id=center.id,code=f'F{n:04d}',name=f'Synthetic Farmer {di:02d}-{n:04d}',phone='',village='TEST DATA') for n in range(1,101)]
            db.add_all(farmers);db.flush()
            db.add_all([CenterFarmer(dairy_id=dairy.id,center_id=center.id,farmer_id=f.id) for f in farmers])
            db.add(V3FarmerLogin(dairy_id=dairy.id,user_id=farmer_user.id,farmer_id=farmers[0].id))
            entries=[]; today=date.today()
            for ix,f in enumerate(farmers):
                for back in range(args.days):
                    for shift in ('morning','evening'):
                        request_id=str(uuid.uuid5(uuid.NAMESPACE_DNS,f'{code}-{f.id}-{back}-{shift}'))
                        entries.append(dict(dairy_id=dairy.id,center_id=center.id,farmer_id=f.id,
                          collector_id=collectors[ix%2].id,collection_date=today-timedelta(days=back),shift=shift,
                          milk_type='cow',quantity_litres=Decimal('8.000'),
                          client_request_id=request_id,state='PRICED',delivery_state='SENT',version=2))
            db.execute(insert(V3MilkCollection),entries)
            request_ids=[item['client_request_id'] for item in entries]
            collections=db.query(V3MilkCollection.id,V3MilkCollection.client_request_id).filter(
                V3MilkCollection.dairy_id==dairy.id,
                V3MilkCollection.client_request_id.in_(request_ids)).all()
            collection_ids={request_id:collection_id for collection_id,request_id in collections}
            quality_rows=[{'dairy_id':dairy.id,'collection_id':collection_id,
                'fat':Decimal('4.000'),'snf':Decimal('8.500'),'tested_by':owner.id}
                for collection_id,_ in collections]
            quality_result=db.execute(insert(V3MilkQualityTest).returning(
                V3MilkQualityTest.id,V3MilkQualityTest.collection_id),quality_rows).all()
            quality_ids={collection_id:quality_id for quality_id,collection_id in quality_result}
            rate=Decimal('25.0000')
            valuation_rows=[{'dairy_id':dairy.id,'collection_id':collection_id,
                'quality_test_id':quality_ids[collection_id],'rate_chart_id':chart.id,
                'rate_per_litre':rate,'amount':(Decimal('8.000')*rate).quantize(Decimal('0.01'))}
                for collection_id,_ in collections]
            db.execute(insert(V3MilkValuation),valuation_rows)
            term_start=today-timedelta(days=6);term_end=today
            period=BillingPeriod(dairy_id=dairy.id,start_date=term_start,end_date=term_end,
                status='FINALIZED',finalized_at=datetime.now(timezone.utc))
            db.add(period);db.flush()
            preview=SettlementService(db,dairy.id).term_preview(term_start,term_end)
            for bill in preview['bills']:
                if not bill['has_activity']:
                    continue
                db.add(CustomerBill(dairy_id=dairy.id,customer_id=bill['customer_id'],
                    period_id=period.id,milk_amount=dec(bill['milk_amount']),
                    feed_amount=dec(bill['feed_amount']),
                    advance_principal=dec(bill['advance_principal']),
                    advance_interest=dec(bill['advance_interest']),
                    anamat_amount=dec(bill['anamat_amount']),payable=dec(bill['payable']),
                    snapshot=bill,created_by=owner.id))
            fixtures.append({'dairy_code':code,'dairy_id':dairy.id,'center_id':center.id,
              'owner_email':owner.email,'collector_emails':[c.email for c in collectors],
              'farmer_email':farmer_user.email,'farmer_id':farmers[0].id,'billing_period_id':period.id,
              'farmer_ids':[f.id for f in farmers]})
        db.commit()
        target=os.path.join(os.path.dirname(__file__),'fixtures.local.json')
        with open(target,'w',encoding='utf-8') as fp: json.dump({'synthetic':True,'days':args.days,'dairies':fixtures},fp,indent=2)
        print(f'Created 10 synthetic dairies, 1,000 farmers, 20 collectors, {10*100*2*args.days:,} priced milk rows and 10 recent billing periods.')
        print(f'Fixture IDs saved to {target}; password is not stored.')

if __name__=='__main__': main()
