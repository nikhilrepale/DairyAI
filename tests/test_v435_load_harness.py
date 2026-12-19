"""Exercise the benchmark with a fake HTTP origin, never a live dairy."""
import argparse
import importlib.util
import json
from pathlib import Path
import threading
from uuid import uuid4

import httpx
import pytest

script=Path(__file__).resolve().parents[1]/'load-tests/scripts/production-scenarios.py'
spec=importlib.util.spec_from_file_location('production_scenarios',script)
h=importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def setup(tmp_path,monkeypatch,preflight_fails=False,replay=False):
    entries=[dict(client_request_id=str(uuid4()),farmer_id=i,collection_date='2027-01-01',
                  shift='morning',milk_type='cow',quantity_litres='8.125',operation='CREATE') for i in (1,2)]
    tasks=[dict(dairy_code='K6TEST01',collector_index=i,entries=[e]) for i,e in enumerate(entries)]
    fixtures=[dict(dairy_code='K6TEST01',collector_tokens=['a','b'],owner_token='c',farmer_ids=[1,2])]
    journal=tmp_path/'journal.json';journal.write_text(json.dumps(tasks))
    args=argparse.Namespace(base='https://test.invalid',journal=journal,batch=15,
                            retries=1,spacing=0,start_jitter=0,require_fresh=True,
                            evidence=tmp_path/'requests.jsonl',readers=False,reports=False,duplicate=False)
    monkeypatch.setattr(h,'safe_api',lambda _:None)
    monkeypatch.setattr(h,'retry_after',lambda *a:0)
    lock=threading.Lock()
    calls=[]
    def handle(req):
        path=req.url.path
        with lock:
            calls.append((req.method,path))
            if req.method=='POST':
                assert sum(p=='/api/v3/collector/offline/bootstrap' for _,p in calls)==2
        if path=='/api/v3/me':
            return httpx.Response(502 if preflight_fails else 200,json={'role':'COLLECTOR','dairy':'Synthetic Load Test Dairy 01'})
        if path=='/api/v3/collector/offline/bootstrap':
            return httpx.Response(200,json={'farmers':[{'id':1},{'id':2}]})
        if path=='/api/v3/collector/collections/batch':
            result=[dict(client_request_id=e['client_request_id'],farmer_id=e['farmer_id'],state='confirmed',
                         record={'id':e['farmer_id']},disposition='replayed' if replay else 'inserted')
                    for e in json.loads(req.content)['entries']]
            return httpx.Response(200,json={'results':result},headers={'X-Request-ID':'test-ref'})
        return httpx.Response(404)
    real=httpx.Client
    monkeypatch.setattr(h.httpx,'Client',lambda **kwargs:real(**kwargs,transport=httpx.MockTransport(handle)))
    return args,fixtures,calls


def test_preflight_failure_sends_no_writes(tmp_path,monkeypatch):
    args,fixtures,calls=setup(tmp_path,monkeypatch,preflight_fails=True)
    with pytest.raises(SystemExit):h.run_load(args,fixtures)
    assert all(method=='GET' for method,_ in calls)


def test_fresh_inserts_and_evidence(tmp_path,monkeypatch):
    args,fixtures,calls=setup(tmp_path,monkeypatch)
    h.run_load(args,fixtures)
    result=json.loads(args.evidence.with_suffix('.summary.json').read_text())
    assert result['confirmed']==2 and result['fresh_insert_run']
    assert result['dispositions']['inserted']==2
    assert result['preflight_status_counts']=={'200':4}
    assert result['status_counts']=={'200':2}
    evidence=[json.loads(line) for line in args.evidence.read_text().splitlines()]
    assert len(evidence)==6
    assert all('token' not in row and '?' not in row['route'] for row in evidence)
    assert all(row['request_id']=='test-ref' for row in evidence if row['phase']=='sync')


def test_strict_fresh_benchmark_rejects_replay(tmp_path,monkeypatch):
    args,fixtures,calls=setup(tmp_path,monkeypatch,replay=True)
    with pytest.raises(SystemExit):h.run_load(args,fixtures)
    result=json.loads(args.evidence.with_suffix('.summary.json').read_text())
    assert result['confirmed']==2 and not result['fresh_insert_run']
    assert result['inserted_entries_per_second']==0
