from importlib.machinery import SourceFileLoader
from pathlib import Path
import json
import pytest

root=Path(__file__).resolve().parents[1]
gate=SourceFileLoader('quality_gate',str(root/'scripts/ci/quality-thresholds.py')).load_module()
baseline=json.loads(gate.BASELINE.read_text())

def evidence():
    summary=dict(confirmed=100,failed_or_review=0,fresh_insert_run=True,
        dispositions=dict(inserted=100,corrected=0,replayed=0,unknown=0),paced_seconds=600,
        status_counts={'200':100},preflight_status_counts={'200':60},
        read_status_counts={'200':394},read_during_sync_status_counts={'200':387},
        farmer_read_status_counts={'200':102},farmer_read_during_sync_status_counts={'200':102},
        read_invalid=0,farmer_read_invalid=0,
        owner_visibility=dict(performed=True,missing=0,incorrect_or_duplicate=0,visible=100))
    summary.update({k:v for k,v in baseline.items() if k.endswith('_ms')})
    return summary,dict(persisted=100,missing=0,incorrect_or_duplicate=0)

def test_baseline_passes():
    assert not gate.assess(*evidence(),baseline)

@pytest.mark.parametrize('key,value',[
    ('confirmed',99),('fresh_insert_run',False),('status_counts',{'200':100,'503':2}),
    ('read_status_counts',{'200':394,'503':1}),('farmer_read_status_counts',{}),
    ('read_during_sync_status_counts',{}),('read_invalid',1),
    ('owner_visibility',{'performed':False}),('sync_success_p95_ms',3001),
    ('read_success_p95_ms',None),('farmer_read_success_p95_ms',float('nan')),
    ('dispositions',dict(inserted=99,replayed=1,corrected=0,unknown=0)),
])
def test_bad_evidence_blocks_release(key,value):
    s,d=evidence();s[key]=value
    assert gate.assess(s,d,baseline)

def test_missing_or_duplicate_db_rows_block():
    s,d=evidence();d['incorrect_or_duplicate']=1
    assert gate.assess(s,d,baseline)
    assert gate.assess(s,{},baseline)

def test_version_and_service_guard(monkeypatch):
    deploy=SourceFileLoader('render_deploy',str(root/'scripts/ci/render-deploy.py')).load_module()
    for k,v in dict(STAGING_URL='https://staging.example.invalid',
                    PRODUCTION_URL='https://production.example.invalid',
                    STAGING_SERVICE_ID='srv-stage',PRODUCTION_SERVICE_ID='srv-prod',
                    GITHUB_SHA='a'*40).items():monkeypatch.setenv(k,v)
    assert deploy.validate()[-1]=='a'*40
    monkeypatch.setattr(deploy,'fetch',lambda url:{'commit':'b'*40,'assets':{'entry':'abc'}})
    with pytest.raises(SystemExit):deploy.verify('https://staging.example.invalid','a'*40)
    monkeypatch.setenv('PRODUCTION_SERVICE_ID','srv-stage')
    with pytest.raises(SystemExit):deploy.validate()
