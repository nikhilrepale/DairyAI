from pathlib import Path
from hashlib import sha256
import re

from sqlalchemy import create_engine, text
from fastapi.testclient import TestClient
from app.services.deployment import schema_state, build_assets, ROLE_FILES
from app.observability import RELEASE


def test_migration_head_is_derived_and_mismatch_fails_closed(tmp_path):
    migrations=tmp_path/'migrations'
    versions=migrations/'versions';versions.mkdir(parents=True)
    (versions/'new.py').write_text("revision='future_head'\ndown_revision=None\nbranch_labels=None\ndepends_on=None\n")
    engine=create_engine('sqlite://')
    assert schema_state(engine,migrations)==(('future_head',),(),False)
    with engine.begin() as conn:
        conn.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32))'))
        conn.execute(text("INSERT INTO alembic_version VALUES ('old_head')"))
    assert schema_state(engine,migrations)==(('future_head',),('old_head',),False)
    with engine.begin() as conn:
        conn.execute(text("UPDATE alembic_version SET version_num='future_head'"))
    assert schema_state(engine,migrations)==(('future_head',),('future_head',),True)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO alembic_version VALUES ('unexpected_head')"))
    assert not schema_state(engine,migrations)[2]
    assert not schema_state(engine,tmp_path/'missing')[2]
    engine.dispose()


def test_mixed_role_shells_report_not_ready(tmp_path):
    (tmp_path/'ecosystem').mkdir()
    for url in ('/owner/','/collector/','/farmer/'):
        (tmp_path/ROLE_FILES[url]).write_text('<script src="/pwa-update.js?v=999"></script>')
    (tmp_path/'pwa-update.js').write_text("const RELEASE='474'")
    (tmp_path/'service-worker.js').write_text('const RELEASE = "474"')
    hashes,ready=build_assets(tmp_path,'474')
    assert '/owner/' in hashes and not ready


def test_actual_required_shell_assets_are_served_with_manifest_hashes():
    from app.main import app
    root=Path(__file__).resolve().parents[2]/'frontend'
    worker=(root/'service-worker.js').read_text()
    required=re.search(r'const REQUIRED_SHELL_ASSETS = \[(.*?)\];',worker,re.S).group(1)
    paths=re.findall(r'"([^"]+)"',required)
    with TestClient(app) as client:
        v=client.get('/api/version')
        assert v.status_code==200 and v.headers['cache-control']=='no-store'
        manifest=v.json()
        assert manifest['release']==RELEASE and manifest['shell_ready'] is True
        for url in paths:
            response=client.get(url)
            assert response.status_code==200,url
            assert sha256(response.content).hexdigest()[:12]==manifest['shell_assets'][url],url
        response=client.get('/service-worker.js')
        assert response.headers['cache-control']=='no-store'
        assert sha256(response.content).hexdigest()[:12]==manifest['assets']['service_worker']


def test_required_asset_missing_prevents_shell_ready(tmp_path):
    (tmp_path/'ecosystem').mkdir()
    for url in ('/owner/','/collector/','/farmer/'):
        (tmp_path/ROLE_FILES[url]).write_text('<script src="/pwa-update.js?v=474"></script>')
    (tmp_path/'pwa-update.js').write_text("const RELEASE='474'")
    (tmp_path/'service-worker.js').write_text('const RELEASE = "474";\nconst REQUIRED_SHELL_ASSETS = ["/app.js"];')
    assert build_assets(tmp_path,'474')[1] is False
    (tmp_path/'app.js').write_text('/* owner startup */')
    build_assets.cache_clear()
    assert build_assets(tmp_path,'474')[1] is True
