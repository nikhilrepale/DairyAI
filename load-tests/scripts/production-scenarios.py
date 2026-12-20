"""Staging-only workload with durable synthetic request journal and DB verification.

Use existing seed/authenticate fixtures. Can interrupt and resume with the same
journal (e.g. restart the staging API); never regenerate UUIDs on retry.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from datetime import date, timedelta, datetime, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import random
import time
from urllib.parse import urlsplit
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
        farmers=t['farmer_ids'][:getattr(args,'entries_per_dairy',None)];tokens=t['collector_tokens']
        if len(tokens)<2 or len(farmers)<len(tokens) or len(farmers)!=len(set(farmers)):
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
    return max(delay,min(60,2**min(attempt,6)))+random.random()


def run_load(args, fixtures):
    safe_api(args.base)
    paced_seconds=getattr(args,'paced_seconds',0)
    farmer_readers=getattr(args,'farmer_readers',False)
    farmer_interval=getattr(args,'farmer_interval',60)
    tasks=json.loads(args.journal.read_text());by_code={t['dairy_code']:t for t in fixtures}
    seen_ids=set();seen_keys=set()
    for task in tasks:
        fixture=by_code.get(task['dairy_code'])
        if not fixture or not all(e['farmer_id'] in fixture['farmer_ids'] for e in task['entries']):
            raise SystemExit('Journal does not match synthetic fixture')
        for entry in task['entries']:
            identity=entry['client_request_id']
            natural=(task['dairy_code'],entry['farmer_id'],entry['collection_date'],entry['shift'],entry['milk_type'])
            if identity in seen_ids or natural in seen_keys or entry.get('operation')!='CREATE':
                raise SystemExit('Journal has duplicate request/natural keys or non-create entries')
            seen_ids.add(identity);seen_keys.add(natural)
    started=time.monotonic()
    writers_done=Event()
    retryable=(429,500,502,503,504,408)
    # Do not overwrite evidence from an earlier run; no bodies, headers or tokens.
    evidence_path=args.evidence or args.journal.with_name(args.journal.stem+'-run-'+uuid4().hex[:8]+'.jsonl')
    evidence_lock=Lock()
    samples=[]
    with evidence_path.open('x'):
        pass
    def request(conn, method, path, phase, route=None, **kwargs):
        before=time.monotonic()
        sample={'ts':datetime.now(timezone.utc).isoformat(timespec='milliseconds'),
                'method':method,'route':route or path.split('?')[0],'phase':phase,
                'during_sync':phase in ('read','farmer_read') and not writers_done.is_set()}
        response=None
        try:
            response=conn.request(method,path,**kwargs)
            sample.update(status=str(response.status_code),request_id=response.headers.get('X-Request-ID'))
            return response
        except httpx.RequestError:
            sample['status']='network'
            raise
        finally:
            sample['ms']=round((time.monotonic()-before)*1000,2)
            with evidence_lock:
                samples.append(sample)
                with evidence_path.open('a',encoding='utf-8') as out:
                    out.write(json.dumps(sample)+'\n')

    def status_counts(rows):
        counts={}
        for row in rows:
            k=row['status'];counts[k]=counts.get(k,0)+1
        return counts
    def preflight_get(conn,path):
        for attempt in range(1,args.retries+1):
            response=None
            try:
                response=request(conn,"GET",path,"preflight")
                if response.status_code not in retryable:
                    response.raise_for_status()
                    return response
            except httpx.RequestError:
                pass
            time.sleep(retry_after(response,attempt))
        raise RuntimeError('Synthetic preflight unavailable; no permission to assume successful authentication')

    def collector_preflight(task):
        token=by_code[task['dairy_code']]['collector_tokens'][task['collector_index']]
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+token},
                          timeout=30,follow_redirects=False) as conn:
            me=preflight_get(conn,'/api/v3/me')
            if me.json().get('role')!='COLLECTOR' or me.json().get('dairy')!='Synthetic Load Test Dairy '+task['dairy_code'][-2:]:
                raise RuntimeError('Collector is not a synthetic fixture account')
            boot=preflight_get(conn,'/api/v3/collector/offline/bootstrap?limit=1000')
            permitted={f['id'] for f in boot.json()['farmers']}
            if not all(e['farmer_id'] in permitted for e in task['entries']):
                raise RuntimeError('Staging collector scope is not the expected synthetic fixture')

    def owner_preflight(t):
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['owner_token']},timeout=30,follow_redirects=False) as conn:
            me=preflight_get(conn,'/api/v3/me').json()
            if me.get('role')!='OWNER' or me.get('dairy')!='Synthetic Load Test Dairy '+t['dairy_code'][-2:]:
                raise RuntimeError('Owner is not a synthetic fixture account')

    def farmer_preflight(t):
        if not t.get('farmer_token') or t.get('farmer_id') not in t['farmer_ids']:
            raise RuntimeError('Authenticated synthetic farmer fixture required')
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['farmer_token']},timeout=30,follow_redirects=False) as conn:
            me=preflight_get(conn,'/api/v3/me').json()
            if (me.get('role')!='FARMER' or me.get('dairy')!='Synthetic Load Test Dairy '+t['dairy_code'][-2:]
                    or me.get('farmer_id')!=t['farmer_id']):
                raise RuntimeError('Farmer identity does not match synthetic fixture')

    # Global barrier: no device can write before every participating identity
    # and collector scope has been validated. Small preflight concurrency.
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            jobs=[pool.submit(collector_preflight,t) for t in tasks]
            if args.readers or args.reports:jobs.extend(pool.submit(owner_preflight,t) for t in fixtures)
            if farmer_readers:jobs.extend(pool.submit(farmer_preflight,t) for t in fixtures)
            for job in jobs:job.result()
    except Exception:
        print(json.dumps({'preflight_failed':True,'status_counts':status_counts(samples),
                          'evidence':str(evidence_path),'writes_started':False},indent=2))
        raise SystemExit('Preflight failed; no sync requests were sent') from None
    preflight_elapsed=time.monotonic()-started
    sync_started=time.monotonic()

    def device(task):
        token=by_code[task['dairy_code']]['collector_tokens'][task['collector_index']]
        confirmed=set();failures=[];dispositions={}
        if args.start_jitter and not paced_seconds:time.sleep(random.random()*args.start_jitter)
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+token},
                          timeout=30,follow_redirects=False) as conn:
            entries=task['entries']
            # Independent fixed-rate device timelines: not a synchronized batch storm.
            # If a previous batch ran late, never send more than the usual spacing.
            batches=(len(entries)+args.batch-1)//args.batch
            slot= paced_seconds/max(1,batches)
            phase=random.random()*slot if paced_seconds else 0
            for off in range(0,len(entries),args.batch):
                if paced_seconds:
                    due=sync_started+phase+(off//args.batch)*slot
                    time.sleep(max(0,due-time.monotonic()))
                chunk=entries[off:off+args.batch]
                pending=chunk;ack_ids={}
                for attempt in range(1,args.retries+1):
                    response=None
                    try:
                        response=request(conn,'POST','/api/v3/collector/collections/batch?include_dispositions=true','sync',json={'entries':pending})
                        if response.status_code==200:
                            result=response.json();expected={e['client_request_id']:e for e in pending}
                            ack={o['client_request_id'] for o in result['results'] if o['state']=='confirmed'
                                and o.get('record',{}).get('id') and o.get('farmer_id')==expected.get(o['client_request_id'],{}).get('farmer_id')}
                            confirmed.update(ack)
                            for o in result['results']:
                                if o['client_request_id'] in ack:
                                    dispositions[o['client_request_id']]=o.get('disposition','unknown')
                            ack_ids.update({o['client_request_id']:o['record']['id'] for o in result['results'] if o['client_request_id'] in ack})
                            conflicts={o['client_request_id'] for o in result['results'] if o['state'] in ('conflict','invalid')}
                            failures.extend(conflicts)
                            pending=[p for p in pending if p['client_request_id'] not in ack|conflicts]
                            if not pending:
                                if args.duplicate:
                                    # Same full payload: compare acknowledged IDs and ensure no changes.
                                    for replay_attempt in range(1,args.retries+1):
                                        try:
                                            retry=request(conn,'POST','/api/v3/collector/collections/batch?include_dispositions=true','duplicate',json={'entries':chunk})
                                        except httpx.RequestError:
                                            time.sleep(retry_after(None,replay_attempt));continue
                                        if retry.status_code==200:
                                            if {o['client_request_id']:o['record']['id'] for o in retry.json()['results'] if o['state']=='confirmed'}!=ack_ids:
                                                failures.append('replay-mismatch')
                                            break
                                        if retry.status_code not in retryable:
                                            failures.append('replay-rejected');break
                                        time.sleep(retry_after(retry,replay_attempt))
                                    else:failures.append('replay-timeout')
                                break
                        elif response.status_code not in retryable:
                            failures.extend(p['client_request_id'] for p in pending);break
                    except (httpx.RequestError,ValueError):pass
                    time.sleep(retry_after(response,attempt))
                else:failures.extend(p['client_request_id'] for p in pending)
                if args.spacing and off+args.batch<len(entries):time.sleep(args.spacing)
        return confirmed,failures,dispositions

    def reports(t):
        token=t['owner_token']; output=[]
        if not t.get('billing_period_id'):raise RuntimeError('Fixture is missing finalized term')
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+token},timeout=30,follow_redirects=False) as conn:
            for kind in ('OWNER_BILLS','SETTLEMENT'):
                key=str(uuid4());deadline=time.monotonic()+180
                while time.monotonic()<deadline:
                    response=request(conn,'POST','/api/v3/report-jobs','report',json={'request_id':key,'kind':kind,'period_id':t['billing_period_id']})
                    if response.status_code in retryable:time.sleep(retry_after(response,2));continue
                    response.raise_for_status();break
                else:raise RuntimeError('Report submission timeout')
                while time.monotonic()<deadline:
                    r=request(conn,'GET','/api/v3/report-jobs/'+key,'report',route='/api/v3/report-jobs/{id}')
                    if r.status_code in retryable:time.sleep(retry_after(r,2));continue
                    r.raise_for_status()
                    if r.json()['status']=='FAILED':raise RuntimeError('Report failed')
                    if r.json()['status']=='COMPLETED':
                        f=request(conn,'GET','/api/v3/report-jobs/'+key+'/file','report',route='/api/v3/report-jobs/{id}/file');f.raise_for_status()
                        if not f.content.startswith(b'%PDF-' if kind=='OWNER_BILLS' else b'PK'):raise RuntimeError('Invalid output')
                        output.append(key);break
                    time.sleep(5)
                else:raise RuntimeError('Report timeout')
        return output

    def verify_owner_visibility(t):
        expected={}
        for task in tasks:
            if task['dairy_code']==t['dairy_code']:
                for e in task['entries']:
                    expected[(e['farmer_id'],e['collection_date'],e['shift'],e['milk_type'])]=Decimal(e['quantity_litres'])
        seen=set();incorrect=0
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['owner_token']},timeout=30,follow_redirects=False) as conn:
            for day in sorted({k[1] for k in expected}):
                offset=0
                while True:
                    path=f'/api/v3/owner/term-ledger/milk?start={day}&end={day}&limit=100&offset={offset}'
                    for attempt in range(1,args.retries+1):
                        response=None
                        try:
                            response=request(conn,'GET',path,'visibility_verify')
                            if response.status_code not in retryable:
                                response.raise_for_status();break
                        except httpx.RequestError:
                            pass
                        time.sleep(retry_after(response,attempt))
                    else:raise RuntimeError('Owner visibility verification unavailable')
                    data=response.json()
                    for row in data['rows']:
                        key=(row['farmer_id'],row['date'],row['shift'],row['milk_type'])
                        if key in expected:
                            if key in seen or Decimal(row['litres'])!=expected[key]:incorrect+=1
                            seen.add(key)
                    next_offset=data.get('next_offset')
                    if next_offset is None:break
                    if not isinstance(next_offset,int) or next_offset<=offset or next_offset>100000:
                        raise RuntimeError('Invalid owner ledger pagination')
                    offset=next_offset
        return len(expected)-len(seen),incorrect,len(seen)

    def reader(t):
        latencies=[];statuses={};invalid=0
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['owner_token']},timeout=30,follow_redirects=False) as conn:
            day=next(task['entries'][0]['collection_date'] for task in tasks if task['dairy_code']==t['dairy_code'])
            paths=[('/api/v3/owner/workflow/pending-entries?limit=80','rows'),
                   (f'/api/v3/owner/term-ledger/milk?start={day}&end={day}&limit=100&offset=0','rows')]
            first=time.monotonic()
            # At least one sustained window; no mutation requests from readers.
            while not writers_done.is_set() or time.monotonic()-first<args.read_seconds:
                for path,key in paths:
                    before=time.monotonic()
                    try:
                        response=request(conn,'GET',path,'read')
                        statuses[str(response.status_code)]=statuses.get(str(response.status_code),0)+1
                        if response.status_code==200:
                            if not isinstance(response.json().get(key),list):invalid+=1
                            else:latencies.append((time.monotonic()-before)*1000)
                        elif response.status_code not in retryable:invalid+=1
                    except httpx.RequestError:statuses['network']=statuses.get('network',0)+1
                    except (ValueError,AttributeError,TypeError):invalid+=1
                    time.sleep(args.read_interval*(.8+random.random()*.4))
        return latencies,statuses,invalid

    def farmer_reader(t):
        invalid=0
        day=next(task['entries'][0]['collection_date'] for task in tasks if task['dairy_code']==t['dairy_code'])
        start=time.monotonic()
        with httpx.Client(base_url=args.base,headers={'Authorization':'Bearer '+t['farmer_token']},timeout=30,follow_redirects=False) as conn:
            # One genuine farmer identity per seeded dairy, not 70 distinct users.
            # Alternate opening the dashboard and bill history.
            paths=[(f'/api/v3/farmer/dashboard?start={day}&end={day}','collections'),
                   ('/api/v3/farmer/bill-history','bills')]
            time.sleep(random.random()*min(farmer_interval,5))
            n=0
            while not writers_done.is_set() or time.monotonic()-start<args.read_seconds:
                path,key=paths[n%len(paths)];n+=1
                try:
                    response=request(conn,'GET',path,'farmer_read')
                    if response.status_code==200:
                        data=response.json()
                        if not isinstance(data,dict) or key not in data:invalid+=1
                    elif response.status_code not in retryable:invalid+=1
                except httpx.RequestError:pass
                except (ValueError,AttributeError,TypeError):invalid+=1
                # Poll writers_done while waiting, but respect
                # the minimum reader duration.
                deadline=time.monotonic()+farmer_interval*(.8+random.random()*.4)
                while time.monotonic()<deadline:
                    if writers_done.is_set() and time.monotonic()-start>=args.read_seconds:return invalid
                    time.sleep(min(1,max(0,deadline-time.monotonic())))
        return invalid

    confirmed=set();failures=[];dispositions={};read_lat=[];read_status={};read_invalid=0
    farmer_invalid=0
    with ThreadPoolExecutor(max_workers=min(40,len(tasks)+(len(fixtures) if args.reports else 0))) as executor, \
         ThreadPoolExecutor(max_workers=min(10,len(fixtures))) as read_executor, \
         ThreadPoolExecutor(max_workers=min(10,len(fixtures))) as farmer_executor:
        readers=[read_executor.submit(reader,t) for t in fixtures] if args.readers else []
        farmer_jobs=[farmer_executor.submit(farmer_reader,t) for t in fixtures] if farmer_readers else []
        try:
            jobs=[executor.submit(device,t) for t in tasks]
            report_jobs=[executor.submit(reports,t) for t in fixtures] if args.reports else []
            for future in jobs:
                c,f,d=future.result();confirmed.update(c);failures.extend(f);dispositions.update(d)
            sync_elapsed=time.monotonic()-sync_started
            writers_done.set()
            for f in report_jobs:f.result()
        finally:
            writers_done.set()
        for future in farmer_jobs:farmer_invalid+=future.result()
        for future in readers:
            l,counts,invalid=future.result();read_lat.extend(l);read_invalid+=invalid
            for k,v in counts.items():read_status[k]=read_status.get(k,0)+v
    # Independent final visibility check, excluded from write/read latency.
    visibility={'missing':0,'incorrect_or_duplicate':0,'visible':0,'performed':bool(args.readers)}
    if args.readers:
        with ThreadPoolExecutor(max_workers=2) as pool:
            try:
                for missing,incorrect,visible in pool.map(verify_owner_visibility,fixtures):
                    visibility['missing']+=missing
                    visibility['incorrect_or_duplicate']+=incorrect
                    visibility['visible']+=visible
            except Exception:
                visibility['error']='Owner ledger verification failed'
    def pct(values,p):
        values=sorted(values)
        return round(values[min(len(values)-1,int((len(values)-1)*p))],1) if values else None
    sync_samples=[r for r in samples if r['phase']=='sync']
    read_samples=[r for r in samples if r['phase']=='read']
    duplicate_samples=[r for r in samples if r['phase']=='duplicate']
    farmer_samples=[r for r in samples if r['phase']=='farmer_read']
    statuses=status_counts(sync_samples)
    lat=[r['ms'] for r in sync_samples]
    success=[r['ms'] for r in sync_samples if r['status']=='200']
    during=[r for r in read_samples if r['during_sync']]
    confirmed_dispositions={k:sum(v==k for v in dispositions.values())
                            for k in ('inserted','corrected','replayed','unknown')}
    fresh_ok=confirmed_dispositions['inserted']==sum(len(x['entries']) for x in tasks)
    per_route={}
    for path in sorted({r['route'] for r in read_samples}):
        rows=[r for r in read_samples if r['route']==path]
        overlap=[r for r in rows if r['during_sync']]
        per_route[path]={'status_counts':status_counts(rows),
                         'success_p95_ms':pct([r['ms'] for r in rows if r['status']=='200'],.95),
                         'during_sync_status_counts':status_counts(overlap),
                         'during_sync_success_p95_ms':pct([r['ms'] for r in overlap if r['status']=='200'],.95)}
    result={'confirmed':len(confirmed),'failed_or_review':len(failures),'status_counts':statuses,
            'dispositions':confirmed_dispositions,'fresh_insert_run':fresh_ok,
            'p50_ms':pct(lat,.5),'p95_ms':pct(lat,.95),'p99_ms':pct(lat,.99),
            'sync_success_p95_ms':pct(success,.95),'sync_success_p99_ms':pct(success,.99),
            'preflight_seconds':round(preflight_elapsed,2),
            'preflight_status_counts':status_counts([r for r in samples if r['phase']=='preflight']),
            'sync_elapsed_seconds_including_preflight':round(sync_elapsed+preflight_elapsed,2),
            'entries_per_second_including_preflight':round(len(confirmed)/max(.001,sync_elapsed+preflight_elapsed),2),
            'sync_elapsed_seconds':round(sync_elapsed,2),
            'confirmed_entries_per_second':round(len(confirmed)/max(.001,sync_elapsed),2),
            'inserted_entries_per_second':round(confirmed_dispositions['inserted']/max(.001,sync_elapsed),2),
            'elapsed_seconds':round(time.monotonic()-started,2),'requests':len(sync_samples),
            'duplicate_status_counts':status_counts(duplicate_samples),
            'report_status_counts':status_counts([r for r in samples if r['phase']=='report']),
            'read_status_counts':status_counts(read_samples),'read_success_p95_ms':pct(read_lat,.95),
            'read_success_p99_ms':pct(read_lat,.99),'read_invalid':read_invalid,
            'read_during_sync_status_counts':status_counts(during),
            'read_during_sync_success_p95_ms':pct([r['ms'] for r in during if r['status']=='200'],.95),
            'read_by_route':per_route,'owner_visibility':visibility,'evidence':str(evidence_path),
            'paced_seconds':paced_seconds,'farmer_read_status_counts':status_counts(farmer_samples),
            'farmer_read_success_p95_ms':pct([r['ms'] for r in farmer_samples if r['status']=='200'],.95),
            'farmer_read_during_sync_status_counts':status_counts([r for r in farmer_samples if r['during_sync']]),
            'farmer_read_invalid':farmer_invalid}
    summary_path=evidence_path.with_suffix('.summary.json')
    with summary_path.open('x',encoding='utf-8') as out:json.dump(result,out,indent=2)
    print(json.dumps(result,indent=2))
    if failures or len(confirmed)!=sum(len(x['entries']) for x in tasks) or read_invalid or farmer_invalid or (farmer_readers and not any(r['status']=='200' for r in farmer_samples)) or (args.readers and not read_lat) or visibility['missing'] or visibility['incorrect_or_duplicate'] or visibility.get('error') or (args.require_fresh and not fresh_ok):
        raise SystemExit(1)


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
                    m.quantity_litres,m.milk_type,count(n.id) AS notices,
                    (SELECT count(*) FROM v3_milk_collections k WHERE k.dairy_id=m.dairy_id
                     AND k.farmer_id=m.farmer_id AND k.collection_date=m.collection_date
                     AND k.shift=m.shift AND k.milk_type=m.milk_type) AS natural_count
                    FROM v3_milk_collections m JOIN dairies d ON d.id=m.dairy_id
                    LEFT JOIN v3_notifications n ON n.collection_id=m.id AND n.kind='MILK_COLLECTED'
                    WHERE d.dairy_code=:code AND m.client_request_id=ANY(:keys)
                    GROUP BY m.id"""),{'code':task['dairy_code'],'keys':list(expected)}).mappings().all()
                seen=set()
                for r in rows:
                    e=expected[r['client_request_id']]
                    if r['client_request_id'] in seen or r['farmer_id']!=e['farmer_id'] or str(r['collection_date'])!=e['collection_date'] or r['shift']!=e['shift'] or r['milk_type']!=e['milk_type'] or r['quantity_litres']!=Decimal(e['quantity_litres']) or r['notices']!=1 or r['natural_count']!=1:bad+=1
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
    p.add_argument('--entries-per-dairy',type=int,help='Prepare only this many synthetic farmers per dairy; minimum two collectors represented')
    p.add_argument('--days',type=int,default=1);p.add_argument('--shifts',nargs='+',choices=['morning','evening'],default=['morning'])
    p.add_argument('--batch',type=int,default=15);p.add_argument('--spacing',type=float,default=1.5)
    p.add_argument('--paced-seconds',type=int,default=0,help='Spread each device’s journal over this many seconds; 0 retains burst behaviour')
    p.add_argument('--farmer-readers',action='store_true',help='One authenticated farmer read loop per synthetic dairy')
    p.add_argument('--farmer-interval',type=float,default=60)
    p.add_argument('--start-jitter',type=float,default=0);p.add_argument('--require-fresh',action='store_true',help='Fail benchmark unless all journal entries are newly inserted')
    p.add_argument('--evidence',type=Path,help='New JSONL request evidence path (default: unique sibling of journal)')
    p.add_argument('--readers',action='store_true',help='One read-only owner loop per dairy (up to ten concurrently)')
    p.add_argument('--read-seconds',type=int,default=60);p.add_argument('--read-interval',type=float,default=5)
    p.add_argument('--retries',type=int,default=12);p.add_argument('--duplicate',action='store_true');p.add_argument('--reports',action='store_true')
    args=p.parse_args()
    if not 1<=args.days<=30 or not 1<=args.batch<=20 or not 1<=args.retries<=30 or (args.action=="prepare" and args.date<date.today()):
        p.error('Use 1–30 days, 1–20 batch, 1–30 retries and a new non-finalized date')
    if not 1<=args.read_interval<=30 or not 1<=args.read_seconds<=14400:p.error('Read interval 1–30 s and duration 1–14400 s')
    if not 0<=args.paced_seconds<=14400 or not 5<=args.farmer_interval<=600:p.error('Paced duration 0–14400 s, farmer interval 5–600 s')
    if args.entries_per_dairy is not None and args.entries_per_dairy<2:p.error('At least two entries per dairy required')
    if not 0<=args.spacing<=30 or not 0<=args.start_jitter<=30:p.error("Spacing and start jitter must be 0–30 seconds")
    fixtures=load_fixture(args.fixtures)
    {'prepare':prepare,'run':run_load,'verify':verify}[args.action](args,fixtures)


if __name__=='__main__':main()
