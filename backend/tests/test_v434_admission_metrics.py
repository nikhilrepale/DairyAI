"""Deterministic concurrency and acquisition tests; no external services."""
import asyncio
import json
import io
import logging

import pytest


def test_gate_read_headroom_fifo_timeout_and_cancel():
    from app.services.admission import AdmissionGate

    async def scenario():
        gate = AdmissionGate(3, 1, 2, 2, 0.08)
        assert (await gate.acquire('sync'))[0]
        assert (await gate.acquire('sync'))[0]
        first = asyncio.create_task(gate.acquire('sync'))
        await asyncio.sleep(0)
        second = asyncio.create_task(gate.acquire('write'))
        await asyncio.sleep(0)
        assert (await gate.acquire('sync')) == (False, 'queue_full')
        assert (await gate.acquire('read'))[0]  # reserved capacity; queue full
        gate.release('sync')
        assert await first == (True, 'accepted')
        assert not second.done()
        gate.release('read')
        assert not second.done()  # reserve remains even if no read uses it
        assert await second == (False, 'wait_timeout')
        gate.release('sync')
        gate.release('sync')
        assert (gate.active, gate.writes, gate.syncs, len(gate.waiters)) == (0, 0, 0, 0)

        assert (await gate.acquire('sync'))[0]
        assert (await gate.acquire('sync'))[0]
        blocked = asyncio.create_task(gate.acquire('sync'))
        await asyncio.sleep(0)
        blocked.cancel()
        with pytest.raises(asyncio.CancelledError):
            await blocked
        # Cancel immediately after grant as well; no leaked permits.
        granted = asyncio.create_task(gate.acquire('sync'))
        await asyncio.sleep(0)
        gate.release('sync')
        granted.cancel()
        with pytest.raises(asyncio.CancelledError):
            await granted
        gate.release('sync')
        assert gate.active == 0 and not gate.waiters

    asyncio.run(scenario())


def test_http_admission_and_logs(monkeypatch):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.services.admission import install_admission
    import app.observability as obs

    monkeypatch.setenv('DB_POOL_SIZE', '3')
    monkeypatch.setenv('MILK_SYNC_CONCURRENCY', '2')
    monkeypatch.setenv('API_READ_RESERVE', '1')
    monkeypatch.setenv('API_ADMISSION_WAIT_SECONDS', '0.04')
    monkeypatch.setenv('DAIRYAI_API_LOG_REQUESTS', 'all')
    stream = io.StringIO()
    logger = logging.Logger('admission-test')
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(obs, '_log', logger)
    app = FastAPI()
    install_admission(app)
    obs.install_api_monitoring(app)

    async def scenario():
        release = asyncio.Event()
        ready = asyncio.Event()
        active = 0

        @app.post('/api/v3/collector/collections/batch')
        async def sync():
            nonlocal active
            active += 1
            if active == 2:
                ready.set()
            await release.wait()
            return {'saved': True}

        @app.get('/api/read')
        async def read():
            return {'ok': True}

        @app.get('/healthz')
        async def health():
            return {'ok': True}

        async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
            path = '/api/v3/collector/collections/batch'
            tasks = [asyncio.create_task(client.post(path)) for _ in range(2)]
            await asyncio.wait_for(ready.wait(), 1)
            assert (await client.get('/api/read')).status_code == 200
            assert (await client.get('/healthz')).status_code == 200
            r = await client.post(path + '?secret=DO_NOT_LOG')
            assert r.status_code == 503 and r.headers['Retry-After'] == '3'
            release.set()
            assert all(r.status_code == 200 for r in await asyncio.gather(*tasks))
            assert app.state.admission_gate.active == 0
        events = [json.loads(line) for line in stream.getvalue().splitlines()]
        failed = next(e for e in events if e['status'] == 503)
        assert failed['rejection_reason'] == 'wait_timeout'
        assert failed['admission_wait_ms'] >= 30
        assert failed['sql_query_count'] == 0
        assert 'DO_NOT_LOG' not in stream.getvalue()

    asyncio.run(scenario())


def test_pool_acquisition_separate_from_sql():
    from sqlalchemy import create_engine, text
    from sqlalchemy.exc import TimeoutError
    from app.database import MeasuredQueuePool
    from app.request_metrics import current_sql, RequestSQL
    from app.telemetry import install_database_metrics

    engine = create_engine('sqlite://', poolclass=MeasuredQueuePool,
                           pool_size=1, max_overflow=0, pool_timeout=0.04)
    install_database_metrics(engine)
    stats = RequestSQL()
    token = current_sql.set(stats)
    try:
        with engine.connect() as conn:
            conn.execute(text('SELECT 1'))
            with pytest.raises(TimeoutError):
                engine.connect()
        assert stats.pool_acquisitions == 2
        assert stats.pool_acquire_ms >= 30
        assert stats.count == 1
        assert stats.milliseconds < stats.pool_acquire_ms
        assert engine.pool.checkedout() == 0
    finally:
        current_sql.reset(token)
        engine.dispose()
