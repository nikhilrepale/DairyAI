import io
import json
import logging
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from app import observability
from app.telemetry import install_database_metrics


def test_request_sql_counts_and_login_logging(monkeypatch):
    monkeypatch.setenv('DAIRYAI_API_LOG_REQUESTS', 'all')
    stream = io.StringIO()
    logger = logging.Logger('metrics-test')
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(observability, '_log', logger)
    engine = create_engine('sqlite://')
    install_database_metrics(engine)
    app = FastAPI()
    observability.install_api_monitoring(app)

    @app.get('/api/query')
    def query():
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
            conn.execute(text('SELECT 2'))
        return {'ok': True}

    @app.post('/api/auth/login')
    def login():
        return {'ok': True}

    with TestClient(app) as client:
        assert client.get('/api/query').status_code == 200
        assert client.post('/api/auth/login', json={'password':'private-value'}).status_code == 200
    first, second = map(json.loads, stream.getvalue().splitlines())
    assert first['sql_query_count'] == first['sql_select_count'] == 2
    assert first['sql_duration_ms'] >= 0
    assert second['sql_query_count'] == 0
    assert 'private-value' not in stream.getvalue()
    engine.dispose()
