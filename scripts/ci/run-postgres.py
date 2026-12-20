"""Migrate and test a disposable loopback PostgreSQL database only."""
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from importlib.machinery import SourceFileLoader
runner=SourceFileLoader('regression', str(Path(__file__).with_name('run-regression.py'))).load_module()
root=runner.ROOT
url=os.environ.get('DAIRYAI_CI_POSTGRES_URL','')
p=urlsplit(url)
if (p.scheme!='postgresql+psycopg' or p.hostname!='127.0.0.1' or p.path!='/dairyai_ci' or p.username!='dairyai_ci'
        or p.query or p.fragment or os.environ.get('DAIRYAI_CI_POSTGRES')!='1'):
    raise SystemExit('Explicit disposable localhost dairyai_ci PostgreSQL required')
out=root/'ci-results';out.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory(prefix='dairyai-postgres-') as tmp:
    env=runner.isolated_env(Path(tmp))
    env.update(DATABASE_URL=url, DAIRYAI_CI_POSTGRES_URL=url, DAIRYAI_CI_POSTGRES='1')
    for command in (
        [sys.executable,'-m','alembic','upgrade','head'],
        [sys.executable,'-m','alembic','upgrade','head'],
        [sys.executable,'-m','pytest','-q','integration_tests','--junitxml',str(out/'postgres.xml')],
    ):
        subprocess.run(command,cwd=root/'backend',env=env,check=True)

runner.assert_junit(out/'postgres.xml')
