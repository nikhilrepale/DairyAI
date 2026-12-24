"""Verify the HTTP shell, not only files on disc.

v496 had a packaged required file whose GET route returned 404. This test
must run for every release before deployment.
"""
from hashlib import sha256
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.main import app, FRONTEND
from app.observability import RELEASE
from app.services import deployment


def test_every_required_shell_asset_is_actually_served_with_manifest_digest(monkeypatch):
    monkeypatch.setattr(deployment, 'schema_state', lambda *_: (('test',), ('test',), True))
    paths = deployment.required_shell_paths(FRONTEND)
    assert '/finalized-bills.js' in paths
    assert len(paths) > 30
    assert deployment.missing_required_shell_routes(app, FRONTEND) == ()
    with_client = TestClient(app)  # No production startup or DB migrations.
    response = with_client.get('/api/version')
    assert response.status_code == 200
    version = response.json()
    assert version['pwa_release'] == RELEASE
    assert version['shell_ready'] is True
    assert version['shell_missing_routes'] == []
    assert response.headers['cache-control'] == 'no-store'
    for url in paths:
        result = with_client.get(url, follow_redirects=False)
        assert result.status_code == 200, (url, result.status_code)
        assert sha256(result.content).hexdigest()[:12] == version['shell_assets'][url], url
        if url.endswith(('.js', '.css')):
            pinned = with_client.get(url + '?v=' + RELEASE, follow_redirects=False)
            assert pinned.status_code == 200, url
            assert pinned.content == result.content, url
    assert 'javascript' in with_client.get('/finalized-bills.js').headers['content-type']


def test_route_validation_fails_when_packaged_file_is_not_exposed(tmp_path):
    (tmp_path/'service-worker.js').write_text('const REQUIRED_SHELL_ASSETS = ["/owner/", "/missing.js"];')
    (tmp_path/'missing.js').write_text('const correctButUnserved = true;')
    incomplete = FastAPI()
    @incomplete.get('/owner/')
    def owner():
        return 'owner'
    assert deployment.required_shell_paths(tmp_path) == ('/owner/', '/missing.js')
    assert deployment.missing_required_shell_routes(incomplete, tmp_path) == ('/missing.js',)
