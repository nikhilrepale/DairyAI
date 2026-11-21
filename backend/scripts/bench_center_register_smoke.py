"""Disposable SQLite request-latency smoke test, not PostgreSQL capacity certification.

Usage: cd backend && PYTHONPATH=. python scripts/bench_center_register_smoke.py
Creates temporary DB with 2500 farmers, 3 days x 2 shifts = 15000 collections.
Tests authenticated FastAPI TestClient calls, including Python HTTP stack.
"""
import os
import tempfile
import time
from datetime import date,timedelta
from pathlib import Path
from statistics import median
from uuid import uuid4

with tempfile.TemporaryDirectory(prefix='dairyai-register-smoke-') as tmp:
    os.environ['DATABASE_URL']='sqlite:///'+str(Path(tmp)/'smoke.db')
    os.environ['JWT_SECRET_KEY']='smoke-only-'+('r'*55)
    from app.database import Base,engine,SessionLocal
    from app.models import (Dairy,User,DairyMembership,Customer,CenterFarmer,
                            CenterCollector,DairyCenter,V3MilkCollection)
    from app.main import app
    from app.security import create_access_token,hash_password
    from fastapi.testclient import TestClient

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        dairy=Dairy(name='Synthetic Dairy',dairy_code='SMOKE-01');db.add(dairy);db.flush()
        user=User(name='Benchmark Collector',email='smoke@example.invalid',password_hash=hash_password('smoke-password-123456'));db.add(user);db.flush()
        db.add(DairyMembership(dairy_id=dairy.id,user_id=user.id,role='COLLECTOR'))
        center=DairyCenter(dairy_id=dairy.id,name='Load Center',code='LC01');db.add(center);db.flush()
        db.add(CenterCollector(dairy_id=dairy.id,center_id=center.id,user_id=user.id))
        dairy_id,collector_id,center_id=dairy.id,user.id,center.id
        db.bulk_insert_mappings(Customer,[dict(dairy_id=dairy_id,code=str(100000+i),name=f'Farmer {i:05d}',active=True) for i in range(2500)])
        db.flush()
        ids=[i for (i,) in db.query(Customer.id).filter_by(dairy_id=dairy_id).all()]
        db.bulk_insert_mappings(CenterFarmer,[dict(dairy_id=dairy_id,center_id=center_id,farmer_id=i) for i in ids])
        rows=[]
        for day in range(3):
            for shift in ('morning','evening'):
                for fid in ids:
                    rows.append(dict(dairy_id=dairy_id,center_id=center_id,farmer_id=fid,collector_id=collector_id,
                                     collection_date=date.today()-timedelta(days=day),shift=shift,
                                     milk_type='cow',quantity_litres=7.5,client_request_id=str(uuid4()),state='RECEIVED',version=1))
        db.bulk_insert_mappings(V3MilkCollection,rows)
        db.commit()
    token=create_access_token(collector_id,dairy_id)
    path='/api/v3/collector/register?collection_date='+str(date.today())+'&shift=morning&limit=50'
    timings=[]
    with TestClient(app) as client:
        for i in range(135):
            q=['','10001','10249','Farmer'][i%4]
            start=time.perf_counter()
            response=client.get(path+'&q='+q,headers={'Authorization':'Bearer '+token})
            elapsed=(time.perf_counter()-start)*1000
            if response.status_code!=200:raise RuntimeError(response.text)
            assert len(response.json()['rows'])<=50
            if i>=15: timings.append(elapsed)
    timings.sort()
    def percentile(frac):return timings[min(len(timings)-1,int((len(timings)-1)*frac))]
    print(f'DATABASE=SQLite local, FARMERS=2500, COLLECTIONS=15000, REQUESTS={len(timings)}')
    print(f'FAST_REGISTER_MS p50={median(timings):.1f}, p95={percentile(.95):.1f}, p99={percentile(.99):.1f}, max={max(timings):.1f}')
    print('Not comparable to PostgreSQL under multiple concurrent remote clients; use dev/load/center_register.k6.js.')
    engine.dispose()
