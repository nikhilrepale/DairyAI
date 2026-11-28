"""Check that API failures can be correlated without logging user secrets."""
import io
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault('DATABASE_URL', 'sqlite:///:memory:')
os.environ.setdefault('JWT_SECRET_KEY', 'test-'+'X'*60)

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
import app.observability as obs


def test_failed_requests_have_ids_but_never_log_private_query_or_headers(monkeypatch):
    monkeypatch.setenv('DAIRYAI_API_LOG_REQUESTS', 'errors')
    stream = io.StringIO()
    logger = logging.Logger('test.api', level=logging.INFO)
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(obs, '_log', logger)
    app = FastAPI()
    obs.install_api_monitoring(app)

    @app.get('/api/ok')
    def ok():
        return {'ok': True}

    @app.get('/api/farmers/{farmer_id}')
    def missing(farmer_id: int):
        raise HTTPException(404, 'No such farmer')

    with TestClient(app) as client:
        good = client.get('/api/ok')
        assert good.status_code == 200 and good.headers.get('x-request-id')
        failed = client.get('/api/farmers/425?invite=VERY_PRIVATE_TOKEN',
                            headers={'Authorization': 'Bearer ANOTHER_PRIVATE_TOKEN'})
        assert failed.status_code == 404
        assert failed.headers.get('x-request-id')
    content = stream.getvalue()
    log = json.loads(content.strip())
    assert log['event'] == 'api_request'
    assert log['method'] == 'GET' and log['status'] == 404
    assert log['route'] == '/api/farmers/{farmer_id}'
    assert log['request_id'] == failed.headers['x-request-id']
    assert 'VERY_PRIVATE_TOKEN' not in content
    assert 'ANOTHER_PRIVATE_TOKEN' not in content
    assert '/api/ok' not in content  # failures-only default


def test_unhandled_exception_is_safely_returned_and_logged(monkeypatch):
    monkeypatch.setenv('DAIRYAI_API_LOG_REQUESTS', 'errors')
    monkeypatch.setenv('DAIRYAI_LOG_TRACEBACKS', '0')
    stream = io.StringIO()
    logger = logging.Logger('test.unhandled', level=logging.INFO)
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(obs, '_log', logger)
    app = FastAPI()
    obs.install_api_monitoring(app)

    @app.get('/api/crash')
    def crash():
        raise RuntimeError('secret balance statement')

    with TestClient(app) as client:
        r = client.get('/api/crash')
    assert r.status_code == 500
    assert r.json()['request_id'] == r.headers['x-request-id']
    assert r.json()['detail'] == 'Internal server error'
    log = json.loads(stream.getvalue().strip())
    assert log['status'] == 500 and log['exception_type'] == 'RuntimeError'
    assert log['request_id'] == r.json()['request_id']
    assert 'secret balance statement' not in stream.getvalue()


def test_release_endpoint_returns_frontend_fingerprints():
    from app.main import app
    with TestClient(app) as client:
        r = client.get('/api/version')
        assert r.status_code == 200
        assert r.json()['release'] == obs.RELEASE
        assert all(len(value) == 12 for value in r.json()['assets'].values())
