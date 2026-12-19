"""Staging-only workload with durable synthetic request journal and DB verification.

Use existing seed/authenticate fixtures. Can interrupt and resume with the same
journal (e.g. restart the staging API); never regenerate UUIDs on retry.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from datetime import date, timedelta
import json
import os
from pathlib import Path
import random
import statistics
import time
from urllib.parse import urlsplit, quote
from uuid import uuid4

import httpx


def safe_api(base):
    origin=urlsplit(base); production=urlsplit(os.environ.get('PRODUCTION_URL',''))
    if (os.getenv('STAGING_CONFIRM')!='I_UNDERSTAND' or origin.scheme!='https'
        or production.scheme!='https' or not origin.hostname or not production.hostname
        or origin.username or origin.password or origin.hostname==production.hostname or origin.path not in ('','/') or origin.query or origin.fragment):
        raise SystemExit('Refusing: explicit distinct HTTPS staging and production origins required')


def safe_db():
    url=os.environ.get('DATABASE_URL','')
    staged=urlsplit(url); prod=urlsplit(os.environ.get('PRODUCTION_DATABASE_URL',''))
    if (os.getenv('DAIRYAI_ENV')!='staging' or os.getenv('LOAD_TEST_CONFIRM')!='ISOLATED_STAGING_DATABASE'
        or not staged.scheme.startswith('postgres') or staged.path!='/dairyai_load'
        or not prod.hostname or staged.hostname==prod.hostname):
        raise SystemExit('Refusing DB verification: isolated staging dairyai_load database and production host required')
    return url


def load_fixture(path):
    fixtures=json.loads(path.read_text())
    if not isinstance(fixtures,list) or not fixtures or any(not t['dairy_code'].startswith('K6TEST') for t in fixtures):
        raise SystemExit('Only K6TEST synthetic dairy fixtures are allowed')
    return fixtures


def prepare(args, fixtures):
    if args.journal.exists():raise SystemExit('Journal exists. Use a fresh filename or run the existing journal.')
    tasks=[]
    for t in fixtures:
        farmers=t['farmer_ids'];tokens=t['collector_tokens']
        if len(tokens)<2 or len(farmers)!=len(set(farmers)):
            raise SystemExit('Need at least two collectors and unique farmer IDs per synthetic dairy')
        for n in range(len(tokens)):
            rows=[]
            for i in range(args.days):
                day=(args.date+timedelta(days=i)).isoformat()
                for shift in args.shifts:
                    for fid in farmers[n::len(tokens)]:
                        rows.append(dict(client_request_id=str(uuid4()),farmer_id=fid,collection_date=day,
                                         shift=shift,milk_type='cow',quantity_litres='8.125',operation='CREATE'))
            tasks.append(dict(dairy_code=t['dairy_code'],collector_index=n,entries=rows))
    # No tokens in journal; persist before first request.
    with args.journal.open('x') as f:json.dump(tasks,f)
    print(f'Prepared {sum(len(t["entries"]) for t in tasks)} entries, {len(tasks)} simulated devices')


def retry_after(response, attempt):
    try:delay=float(response.headers.get('Retry-After','0')) if response else 0
    except ValueError:delay=0
    return max(delay,min(60,2**min(attempt,6))*(.75+random.random()*.5))


def run_load(args, fixtures):
    safe_api(args.base)
    tasks=json.loads(args.journal.read_text());by_code={t['dairy_code']:t for t in fixtures}
    for task in tasks:
        fixture=by_code.get(task['dairy_code'])
        if not fixture or not all(e['farmer_id'] in fixture['farmer_ids'] for e in task['entries']):
            raise SystemExit('Journal does not match synthetic fixture')
    started=time.monotonic()
    writers_done=Event()
    def preflight_get(conn,path):
        for attempt in range(1,args.retries+1):
            response=None
            try:
                response=conn.get(path)
                if response.status_code not in (429,503,500,408):
                    response.raise_for_status()
                    return response
            except httpx.RequestError:
                pass
            time.sleep(retry_after(response,attempt))
        raise RuntimeError('Synthetic preflight unavailable; no permission to assume successful authentication')

    def device(task):
        token=by_code[task['dairy_code']]['collector_tokens'][task['collector_index']]
        latencies=[];statuses={};confirmed=set();failures=[]
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+token},
                          timeout=30,follow_redirects=False) as conn:
            # Prove auth role and synthetic tenant before any writes.
            me=preflight_get(conn,'/api/v3/me')
            if me.json().get('role')!='COLLECTOR' or me.json().get('dairy')!='Synthetic Load Test Dairy '+task['dairy_code'][-2:]:
                raise RuntimeError('Collector is not a synthetic fixture account')
            boot=preflight_get(conn,'/api/v3/collector/offline/bootstrap?limit=1000')
            permitted={f['id'] for f in boot.json()['farmers']}
            if not all(e['farmer_id'] in permitted for e in task['entries']):
                raise RuntimeError('Staging collector scope is not the expected synthetic fixture')
            entries=task['entries']
            for off in range(0,len(entries),args.batch):
                chunk=entries[off:off+args.batch]
                pending=chunk;ack_ids={}
                for attempt in range(1,args.retries+1):
                    response=None
                    try:
                        before=time.monotonic()
                        response=conn.post('/api/v3/collector/collections/batch',json={'entries':pending})
                        latencies.append((time.monotonic()-before)*1000)
                        statuses[str(response.status_code)]=statuses.get(str(response.status_code),0)+1
                        if response.status_code==200:
                            result=response.json();expected={e['client_request_id']:e for e in pending}
                            ack={o['client_request_id'] for o in result['results'] if o['state']=='confirmed'
                                and o.get('record',{}).get('id') and o.get('farmer_id')==expected.get(o['client_request_id'],{}).get('farmer_id')}
                            confirmed.update(ack)
                            ack_ids.update({o['client_request_id']:o['record']['id'] for o in result['results'] if o['client_request_id'] in ack})
                            conflicts={o['client_request_id'] for o in result['results'] if o['state'] in ('conflict','invalid')}
                            failures.extend(conflicts)
                            pending=[p for p in pending if p['client_request_id'] not in ack|conflicts]
                            if not pending:
                                if args.duplicate:
                                    # Same full payload: compare acknowledged IDs and ensure no changes.
                                    for replay_attempt in range(1,args.retries+1):
                                        retry=conn.post('/api/v3/collector/collections/batch',json={'entries':chunk})
                                        statuses[str(retry.status_code)]=statuses.get(str(retry.status_code),0)+1
                                        if retry.status_code==200:
                                            if {o['client_request_id']:o['record']['id'] for o in retry.json()['results'] if o['state']=='confirmed'}!=ack_ids:
                                                failures.append('replay-mismatch')
                                            break
                                        if retry.status_code not in (429,503,500,408):
                                            failures.append('replay-rejected');break
                                        time.sleep(retry_after(retry,replay_attempt))
                                    else:failures.append('replay-timeout')
                                break
                        elif response.status_code not in (429,503,500,408):
                            failures.extend(p['client_request_id'] for p in pending);break
                    except (httpx.RequestError,ValueError):statuses['network']=statuses.get('network',0)+1
                    time.sleep(retry_after(response,attempt))
                else:failures.extend(p['client_request_id'] for p in pending)
                if args.spacing:time.sleep(args.spacing)
        return latencies,statuses,confirmed,failures

    def reports(t):
        token=t['owner_token']; output=[]
        if not t.get('billing_period_id'):raise RuntimeError('Fixture is missing finalized term')
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+token},timeout=30,follow_redirects=False) as conn:
            me=preflight_get(conn,'/api/v3/me')
            if me.json().get('role')!='OWNER' or me.json().get('dairy')!='Synthetic Load Test Dairy '+t['dairy_code'][-2:]:
                raise RuntimeError('Owner is not a synthetic fixture account')
            for kind in ('OWNER_BILLS','SETTLEMENT'):
                key=str(uuid4());deadline=time.monotonic()+180
                while time.monotonic()<deadline:
                    response=conn.post('/api/v3/report-jobs',json={'request_id':key,'kind':kind,'period_id':t['billing_period_id']})
                    if response.status_code in (429,503):time.sleep(retry_after(response,2));continue
                    response.raise_for_status();break
                else:raise RuntimeError('Report submission timeout')
                while time.monotonic()<deadline:
                    r=conn.get('/api/v3/report-jobs/'+key)
                    if r.status_code in (429,503):time.sleep(retry_after(r,2));continue
                    r.raise_for_status()
                    if r.json()['status']=='FAILED':raise RuntimeError('Report failed')
                    if r.json()['status']=='COMPLETED':
                        f=conn.get('/api/v3/report-jobs/'+key+'/file');f.raise_for_status()
                        if not f.content.startswith(b'%PDF-' if kind=='OWNER_BILLS' else b'PK'):raise RuntimeError('Invalid output')
                        output.append(key);break
                    time.sleep(5)
                else:raise RuntimeError('Report timeout')
        return output

    def reader(t):
        latencies=[];statuses={};invalid=0
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['owner_token']},timeout=30,follow_redirects=False) as conn:
            me=preflight_get(conn,'/api/v3/me').json()
            if me.get('role')!='OWNER' or me.get('dairy')!='Synthetic Load Test Dairy '+t['dairy_code'][-2:]:
                raise RuntimeError('Owner is not a synthetic fixture account')
            day=next(task['entries'][0]['collection_date'] for task in tasks if task['dairy_code']==t['dairy_code'])
            paths=[('/api/v3/owner/workflow/pending-entries?limit=80','rows'),
                   (f'/api/v3/owner/term-ledger/milk?start={day}&end={day}&limit=100&offset=0','rows')]
            first=time.monotonic()
            # At least one sustained window; no mutation requests from readers.
            while not writers_done.is_set() or time.monotonic()-first<args.read_seconds:
                for path,key in paths:
                    before=time.monotonic()
                    try:
                        response=conn.get(path)
                        statuses[str(response.status_code)]=statuses.get(str(response.status_code),0)+1
                        if response.status_code==200:
                            latencies.append((time.monotonic()-before)*1000)
                            if not isinstance(response.json().get(key),list):invalid+=1
                        elif response.status_code not in (429,503,500,408):invalid+=1
                    except (httpx.RequestError,ValueError):statuses['network']=statuses.get('network',0)+1
                    time.sleep(args.read_interval*(.8+random.random()*.4))
        return latencies,statuses,invalid

    lat=[];statuses={};confirmed=set();failures=[];read_lat=[];read_status={};read_invalid=0
    with ThreadPoolExecutor(max_workers=min(40,len(tasks)+(len(fixtures) if args.reports else 0))) as executor, \
         ThreadPoolExecutor(max_workers=min(10,len(fixtures))) as read_executor:
        readers=[read_executor.submit(reader,t) for t in fixtures] if args.readers else []
        try:
            jobs=[executor.submit(device,t) for t in tasks]
            report_jobs=[executor.submit(reports,t) for t in fixtures] if args.reports else []
            for future in jobs:
                l,s,c,f=future.result();lat.extend(l);confirmed.update(c);failures.extend(f)
                for k,v in s.items():statuses[k]=statuses.get(k,0)+v
            sync_elapsed=round(time.monotonic()-started,1)
            for f in report_jobs:f.result()
        finally:
            writers_done.set()
        for future in readers:
            l,counts,invalid=future.result();read_lat.extend(l);read_invalid+=invalid
            for k,v in counts.items():read_status[k]=read_status.get(k,0)+v
    def pct(values,p):
        values=sorted(values)
        return round(values[min(len(values)-1,int((len(values)-1)*p))],1) if values else None
    result={'confirmed':len(confirmed),'failed_or_review':len(failures),'status_counts':statuses,
            'p50_ms':pct(lat,.5),'p95_ms':pct(lat,.95),'p99_ms':pct(lat,.99),
            'sync_elapsed_seconds_including_preflight':sync_elapsed,
            'entries_per_second_including_preflight':round(len(confirmed)/max(.001,sync_elapsed),2),
            'elapsed_seconds':round(time.monotonic()-started,1),'requests':sum(statuses.values()),
            'read_status_counts':read_status,'read_success_p95_ms':pct(read_lat,.95),
            'read_success_p99_ms':pct(read_lat,.99),'read_invalid':read_invalid}
    print(json.dumps(result,indent=2))
    if failures or len(confirmed)!=sum(len(x['entries']) for x in tasks) or read_invalid or (args.readers and not read_lat):raise SystemExit(1)


def verify(args,fixtures):
    from sqlalchemy import create_engine,text
    from decimal import Decimal
    url=safe_db()
    if url.startswith('postgres://'):url=url.replace('postgres://','postgresql://',1)
    if url.startswith('postgresql://'):url=url.replace('postgresql://','postgresql+psycopg://',1)
    engine=create_engine(url,hide_parameters=True)
    tasks=json.loads(args.journal.read_text())
    missing=bad=0;count=0
    with engine.connect() as conn:
        conn.execute(text('SET TRANSACTION READ ONLY'))
        for task in tasks:
            for off in range(0,len(task['entries']),200):
                expected={e['client_request_id']:e for e in task['entries'][off:off+200]}
                rows=conn.execute(text("""SELECT m.client_request_id,m.farmer_id,m.collection_date,m.shift,
                    m.quantity_litres,m.milk_type,count(n.id) AS notices
                    FROM v3_milk_collections m JOIN dairies d ON d.id=m.dairy_id
                    LEFT JOIN v3_notifications n ON n.collection_id=m.id AND n.kind='MILK_COLLECTED'
                    WHERE d.dairy_code=:code AND m.client_request_id=ANY(:keys)
                    GROUP BY m.id"""),{'code':task['dairy_code'],'keys':list(expected)}).mappings().all()
                seen=set()
                for r in rows:
                    e=expected[r['client_request_id']]
                    if r['client_request_id'] in seen or r['farmer_id']!=e['farmer_id'] or str(r['collection_date'])!=e['collection_date'] or r['shift']!=e['shift'] or r['milk_type']!=e['milk_type'] or r['quantity_litres']!=Decimal(e['quantity_litres']) or r['notices']!=1:bad+=1
                    seen.add(r['client_request_id'])
                count+=len(seen);missing+=len(expected)-len(seen)
        size=conn.execute(text('SELECT pg_database_size(current_database())')).scalar_one()
    engine.dispose()
    print(json.dumps({'persisted':count,'missing':missing,'incorrect_or_duplicate':bad,'database_bytes':size},indent=2))
    if missing or bad:raise SystemExit(1)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('action',choices=['prepare','run','verify'])
    p.add_argument('--fixtures',type=Path,required=True);p.add_argument('--journal',type=Path,required=True)
    p.add_argument('--base',default=os.getenv('BASE_URL',''));p.add_argument('--date',type=date.fromisoformat,default=date.today()+timedelta(days=1))
    p.add_argument('--days',type=int,default=1);p.add_argument('--shifts',nargs='+',choices=['morning','evening'],default=['morning'])
    p.add_argument('--batch',type=int,default=15);p.add_argument('--spacing',type=float,default=.5)
    p.add_argument('--readers',action='store_true',help='One read-only owner loop per dairy (up to ten concurrently)')
    p.add_argument('--read-seconds',type=int,default=60);p.add_argument('--read-interval',type=float,default=5)
    p.add_argument('--retries',type=int,default=12);p.add_argument('--duplicate',action='store_true');p.add_argument('--reports',action='store_true')
    args=p.parse_args()
    if not 1<=args.days<=30 or not 1<=args.batch<=20 or not 1<=args.retries<=30 or (args.action=="prepare" and args.date<date.today()):
        p.error('Use 1–30 days, 1–20 batch, 1–30 retries and a new non-finalized date')
    if not 1<=args.read_interval<=30 or not 1<=args.read_seconds<=1800:p.error('Read interval 1–30 s and duration 1–1800 s')
    fixtures=load_fixture(args.fixtures)
    {'prepare':prepare,'run':run_load,'verify':verify}[args.action](args,fixtures)


if __name__=='__main__':main()
