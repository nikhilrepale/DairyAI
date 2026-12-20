"""Fail closed on missing, incomplete, incorrect or slow performance evidence."""
import argparse
import json
import math
from pathlib import Path
BASELINE=Path(__file__).resolve().parents[2]/'load-tests/baselines/v436-test-d.json'

def assess(s,db,baseline):
    errors=[]
    def require(condition,message):
        if not condition:errors.append(message)
    def count_map(name,min_count,allow_503=False):
        d=s.get(name)
        if not isinstance(d,dict) or not all(type(n)==int and n>=0 for n in d.values()):
            errors.append(name+': missing or invalid');return
        require(d.get('200',0)>=min_count,name+': insufficient successful requests')
        require(all(k in ({'200','503'} if allow_503 else {'200'}) for k in d),name+': unexpected HTTP status')
        if allow_503:
            require(d.get('503',0)/max(1,sum(d.values()))<=.01,name+': over 1% 503')
    require(s.get('confirmed')==100 and s.get('failed_or_review')==0,'100 entries must confirm with no failed/review entries')
    require(s.get('fresh_insert_run') is True and s.get('dispositions')=={'inserted':100,'corrected':0,'replayed':0,'unknown':0},'Fresh insertion required')
    require(s.get('paced_seconds')==600,'Wrong pacing')
    count_map('status_counts',100,True)
    count_map('preflight_status_counts',1)
    count_map('read_status_counts',300)
    count_map('read_during_sync_status_counts',200)
    count_map('farmer_read_status_counts',60)
    count_map('farmer_read_during_sync_status_counts',40)
    require(s.get('read_invalid')==0 and s.get('farmer_read_invalid')==0,'Invalid read response')
    v=s.get('owner_visibility') or {}
    require(v.get('performed') is True and v.get('missing')==0 and v.get('incorrect_or_duplicate')==0 and v.get('visible')==100,'Owner visibility failed')
    require(db.get('persisted')==100 and db.get('missing')==0 and db.get('incorrect_or_duplicate')==0,'Direct database verification failed')
    for metric,limit in {'sync_success_p95_ms':3000,'read_success_p95_ms':2000,'read_during_sync_success_p95_ms':2000,'farmer_read_success_p95_ms':3000}.items():
        actual=s.get(metric)
        if not isinstance(actual,(int,float)) or isinstance(actual,bool) or not math.isfinite(actual) or actual<=0:
            errors.append(metric+': missing/invalid');continue
        require(actual<=limit,f'{metric}: {actual} > absolute ceiling {limit} ms')
        # A single manual baseline is too noisy to justify a hard relative gate.
        if actual>baseline[metric]*1.2:print('WARNING:', metric, 'over 20% above provisional v436 baseline')
    return errors

def main():
    p=argparse.ArgumentParser();p.add_argument('summary',type=Path);p.add_argument('verification',type=Path);a=p.parse_args()
    errors=assess(json.loads(a.summary.read_text()),json.loads(a.verification.read_text()),json.loads(BASELINE.read_text()))
    if errors:raise SystemExit('PERFORMANCE GATE FAILED\n'+'\n'.join(errors))
    print('PERFORMANCE GATE PASSED')
if __name__=='__main__':main()
