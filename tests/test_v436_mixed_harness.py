"""Paced mixed-role load with synthetic identities and an in-memory HTTP origin."""
import argparse
import json
import threading
from datetime import date
from pathlib import Path
import httpx
import pytest
from test_v435_load_harness import h


def setup(tmp_path, monkeypatch, wrong_farmer=False):
    journal=tmp_path/'journal.json'
    fixture=dict(dairy_code='K6TEST01',collector_tokens=['a','b'],owner_token='c',
                 farmer_token='d',farmer_id=1,farmer_ids=[1,2,3,4,5,6])
    h.prepare(argparse.Namespace(journal=journal, date=date(2027,1,1), days=1,
                                shifts=['morning'], entries_per_dairy=4), [fixture])
    tasks=json.loads(journal.read_text())
    assert sum(len(t['entries']) for t in tasks)==4
    records=[]; calls=[]; lock=threading.Lock()
    args=argparse.Namespace(base='https://test.invalid',journal=journal,batch=1,
        retries=1,spacing=0,start_jitter=0,require_fresh=True,
        evidence=tmp_path/'requests.jsonl',readers=True,reports=False,duplicate=False,
        paced_seconds=.1,farmer_readers=True,farmer_interval=.005,read_seconds=.12,read_interval=.005)
    monkeypatch.setattr(h,'safe_api',lambda _:None)
    monkeypatch.setattr(h,'retry_after',lambda *a:0)
    def handle(req):
        path=req.url.path;token=req.headers['Authorization'].split()[-1]
        with lock:
            calls.append((token,req.method,path))
            if path=='/api/v3/me':
                return httpx.Response(200,json={'role':{'a':'COLLECTOR','b':'COLLECTOR','c':'OWNER','d':'FARMER'}[token],
                   'dairy':'Synthetic Load Test Dairy 01','farmer_id':2 if wrong_farmer else 1})
            if path=='/api/v3/collector/offline/bootstrap':
                return httpx.Response(200,json={'farmers':[{'id':i} for i in fixture['farmer_ids']]})
            if path=='/api/v3/collector/collections/batch':
                assert token in ('a','b')
                assert ('d','GET','/api/v3/me') in calls
                entries=json.loads(req.content)['entries']
                assert len(entries)==1
                records.extend(dict(farmer_id=e['farmer_id'],date=e['collection_date'],
                    shift=e['shift'],milk_type=e['milk_type'],litres=e['quantity_litres']) for e in entries)
                return httpx.Response(200,json={'results':[dict(client_request_id=e['client_request_id'],
                    farmer_id=e['farmer_id'],state='confirmed',record={'id':e['farmer_id']},
                    disposition='inserted') for e in entries]})
            if path.startswith('/api/v3/owner/'):
                assert token=='c'
                return httpx.Response(200,json={'rows':list(records)})
            if path=='/api/v3/farmer/dashboard':
                assert token=='d';return httpx.Response(200,json={'collections':[]})
            if path=='/api/v3/farmer/bill-history':
                assert token=='d';return httpx.Response(200,json={'bills':[]})
            return httpx.Response(404)
    real=httpx.Client
    monkeypatch.setattr(h.httpx,'Client',lambda **kw:real(**kw,transport=httpx.MockTransport(handle)))
    return args,[fixture],calls


def test_paced_collectors_owner_and_farmer(tmp_path,monkeypatch):
    args,fixtures,calls=setup(tmp_path,monkeypatch)
    h.run_load(args,fixtures)
    result=json.loads(args.evidence.with_suffix('.summary.json').read_text())
    assert result['confirmed']==4 and result['fresh_insert_run']
    assert result['owner_visibility']['visible']==4
    assert result['farmer_read_status_counts']['200']>0
    assert result['farmer_read_invalid']==0
    assert ('d','GET','/api/v3/farmer/dashboard') in calls
    assert ('d','GET','/api/v3/farmer/bill-history') in calls


def test_wrong_farmer_identity_stops_all_writes(tmp_path,monkeypatch):
    args,fixtures,calls=setup(tmp_path,monkeypatch,wrong_farmer=True)
    with pytest.raises(SystemExit):h.run_load(args,fixtures)
    assert all(method=='GET' for _,method,_ in calls)
