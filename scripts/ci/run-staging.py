"""Run paced Test D on staging only. No deletion, no real dairy data."""
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import date
from urllib.parse import urlsplit
from importlib.machinery import SourceFileLoader

root=Path(__file__).resolve().parents[2]
harness=root/'load-tests/scripts/production-scenarios.py'
scenario=SourceFileLoader('scenario', str(harness)).load_module()
deploy=SourceFileLoader('deploy', str(Path(__file__).with_name('render-deploy.py'))).load_module()

def run(*args, stdout=None):
    subprocess.run([sys.executable,*map(str,args)],cwd=root,check=True,stdout=stdout)

stage,prod,_,_,sha=deploy.validate()
deploy.verify(stage,sha)
os.environ.update(BASE_URL=stage, STAGING_CONFIRM='I_UNDERSTAND', DAIRYAI_ENV='staging',
                  LOAD_TEST_CONFIRM='ISOLATED_STAGING_DATABASE', DATABASE_URL=os.environ['STAGING_DATABASE_URL'],
                  PRODUCTION_DATABASE_URL='postgresql://'+os.environ['PRODUCTION_DATABASE_HOST']+'/production')
scenario.safe_api(stage)
url=scenario.safe_db()
collection_date=date.fromisoformat(os.environ['COLLECTION_DATE'])
if collection_date<date.today():raise SystemExit('Use a fresh staging date today or later')
if not os.environ.get('LOAD_TEST_PASSWORD'):raise SystemExit('Synthetic password missing')
fixture=json.loads(os.environ['STAGING_FIXTURES_JSON'])
if fixture.get('synthetic') is not True or len(fixture.get('dairies',[]))!=10:
    raise SystemExit('Exactly 10 seeded synthetic dairies required')
dairies=fixture['dairies'];codes=[f['dairy_code'] for f in dairies]
if len(set(codes))!=10 or not all(c.startswith('K6TEST') for c in codes):
    raise SystemExit('Invalid synthetic dairy codes')
if any(len(set(f['farmer_ids']))<10 or len(f['collector_emails'])!=2 for f in dairies):
    raise SystemExit('Need 10 distinct farmers and 2 collectors per dairy')
# DB-side preflight: stop before any sync if date is already used or staging
# contains non-synthetic tenants. Never clean up a database automatically.
from sqlalchemy import create_engine,text
if url.startswith('postgres://'):url=url.replace('postgres://','postgresql://',1)
if url.startswith('postgresql://'):url=url.replace('postgresql://','postgresql+psycopg://',1)
engine=create_engine(url,hide_parameters=True)
with engine.connect() as c:
    c.execute(text('SET TRANSACTION READ ONLY'))
    if c.execute(text('SELECT current_database()')).scalar_one()!='dairyai_load':raise SystemExit('Wrong staging database')
    if c.execute(text("SELECT count(*) FROM dairies WHERE dairy_code NOT LIKE 'K6TEST%'")).scalar_one():raise SystemExit('Non-synthetic dairies exist in staging DB')
    if c.execute(text('SELECT count(*) FROM dairies WHERE dairy_code=ANY(:codes)'),{'codes':codes}).scalar_one()!=10:raise SystemExit('Staging DB does not match fixtures')
    for fixture_dairy in dairies:
        selected=fixture_dairy['farmer_ids'][:10]
        if c.execute(text('SELECT count(*) FROM customers f JOIN dairies d ON d.id=f.dairy_id WHERE d.dairy_code=:code AND f.id=ANY(:ids)'),{'code':fixture_dairy['dairy_code'],'ids':selected}).scalar_one()!=10:
            raise SystemExit('Farmer fixture IDs do not match staging database')
        if c.execute(text("SELECT count(*) FROM billing_periods b JOIN dairies d ON d.id=b.dairy_id WHERE d.dairy_code=:code AND b.start_date<=:day AND b.end_date>=:day AND b.status='FINALIZED'"),{'code':fixture_dairy['dairy_code'],'day':collection_date}).scalar_one():
            raise SystemExit('Collection date falls in finalized billing period')
    if c.execute(text('SELECT count(*) FROM v3_milk_collections m JOIN dairies d ON m.dairy_id=d.id WHERE d.dairy_code=ANY(:codes) AND m.collection_date=:day'),{'codes':codes,'day':collection_date}).scalar_one():raise SystemExit('Date already used; choose a new date')
engine.dispose()
private=root/'load-tests/scripts/fixtures.local.json'
tenants=root/'load-tests/config/tenants.local.json'
out=root/'ci-results';out.mkdir(exist_ok=True)
journal=out/'journal.json'
if private.exists() or tenants.exists():
    raise SystemExit("Refusing to overwrite existing fixture files; use a clean CI checkout")
try:
    with private.open('x') as f:json.dump(fixture,f)
    run(root/'load-tests/scripts/authenticate-fixtures.py')
    common=['--fixtures',tenants,'--journal',journal]
    run(harness,'prepare',*common,'--date',collection_date,'--entries-per-dairy',10)
    deploy.verify(stage,sha)
    run(harness,'run',*common,'--base',stage,'--batch',1,'--spacing',1.5,
        '--paced-seconds',600,'--readers','--read-seconds',600,'--read-interval',30,
        '--farmer-readers','--farmer-interval',60,'--require-fresh','--evidence',out/'requests.jsonl')
    with (out/'database-verification.json').open('x') as f:run(harness,'verify',*common,stdout=f)
    run(root/'scripts/ci/quality-thresholds.py',out/'requests.summary.json',out/'database-verification.json')
    deploy.verify(stage,sha)
finally:
    private.unlink(missing_ok=True)
    tenants.unlink(missing_ok=True)
