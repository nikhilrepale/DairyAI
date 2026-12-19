"""No live infrastructure required for deterministic v435 regression tests."""
import asyncio
import io
import json
import logging

from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.pool import QueuePool


def test_partitioned_admission_and_bounded_priority():
    from app.services.admission import AdmissionGate

    async def scenario():
        gate=AdmissionGate(3,1,2,16,1,{'read':6,'write':3,'sync':6,'report':1})
        assert (await gate.acquire('sync'))[0]
        assert (await gate.acquire('sync'))[0]
        assert (await gate.acquire('read'))[0]
        queued=[asyncio.create_task(gate.acquire('sync')) for _ in range(6)]
        await asyncio.sleep(0)
        assert await gate.acquire('sync')==(False,'queue_full')
        read=asyncio.create_task(gate.acquire('read'))
        write=asyncio.create_task(gate.acquire('write'))
        await asyncio.sleep(0)
        assert gate.snapshot()[1]=={'read':1,'write':1,'sync':6,'report':0}
        gate.release('read')
        assert await read==(True,'accepted')
        gate.release('sync')
        assert await write==(True,'accepted') # interactive request goes before sync
        gate.release('write')
        assert await queued[0]==(True,'accepted')
        for t in queued[1:]:
            t.cancel()
        await asyncio.gather(*queued[1:],return_exceptions=True)
        gate.release('read')
        gate.release('sync')
        gate.release('sync')
        assert gate.active==0 and not gate.waiters

        # When both classes remain eligible, the fourth queued grant is background.
        gate=AdmissionGate(1,0,1,16,1,{'read':6,'write':3,'sync':6,'report':1})
        await gate.acquire('read')
        sync=asyncio.create_task(gate.acquire('sync'))
        reads=[asyncio.create_task(gate.acquire('read')) for _ in range(4)]
        await asyncio.sleep(0)
        for r in reads[:3]:
            gate.release('read')
            assert await r==(True,'accepted')
        gate.release('read')
        assert await sync==(True,'accepted')
        gate.release('sync')
        assert await reads[3]==(True,'accepted')
        gate.release('read')
        assert gate.active==0
    asyncio.run(scenario())


def test_measurement_contains_connection_cleanup(monkeypatch):
    from app import observability
    from app.telemetry import install_database_metrics
    from app.database import MeasuredSession
    from sqlalchemy.orm import sessionmaker
    stream=io.StringIO()
    logger=logging.Logger('v435-test')
    logger.addHandler(logging.StreamHandler(stream))
    monkeypatch.setattr(observability,'_log',logger)
    monkeypatch.setenv('DAIRYAI_API_LOG_REQUESTS','all')
    engine=create_engine('sqlite://',poolclass=QueuePool,connect_args={'check_same_thread':False})
    install_database_metrics(engine)
    factory=sessionmaker(bind=engine,class_=MeasuredSession)
    def db():
        session=factory()
        try:
            yield session
        finally:
            session.close()
    app=FastAPI()
    observability.install_api_monitoring(app)
    @app.get('/api/query')
    def query(session=Depends(db)):
        session.execute(text('SELECT 1'))
        return {'ok':True}
    with TestClient(app) as client:
        response=client.get('/api/query')
    event=json.loads(stream.getvalue())
    assert response.headers['X-Request-ID']==event['request_id']
    assert event['pool_hold_ms']>0
    assert event['pool_hold_max_ms']>0
    assert event['session_close_ms']>=0
    assert event['duration_ms']>=event['response_start_ms']
    assert engine.pool.checkedout()==0
    engine.dispose()


def test_sync_tenants_round_robin_and_cap():
    from app.services.admission import AdmissionGate
    async def scenario():
        gate=AdmissionGate(1,0,1,16,1,{'read':6,'write':3,'sync':6,'report':1},tenant_waiters=2)
        await gate.acquire('sync')
        a=[asyncio.create_task(gate.acquire('sync',lambda: 1)) for _ in range(2)]
        b=[asyncio.create_task(gate.acquire('sync',lambda: 2)) for _ in range(2)]
        c=asyncio.create_task(gate.acquire('sync',lambda: 3))
        await asyncio.sleep(0)
        assert await gate.acquire('sync',lambda: 1)==(False,'tenant_queue_full')
        for t in (a[0],b[0],c,a[1],b[1]):
            gate.release('sync')
            assert await t==(True,'accepted')
        gate.release('sync')
        assert not gate.waiters and not gate.sync_order and gate.active==0
    asyncio.run(scenario())


def test_only_verified_tenant_claim_used_for_scheduling(monkeypatch):
    from app.services.admission import _sync_tenant_hint
    from app.security import create_access_token
    import jwt
    monkeypatch.setenv('JWT_SECRET_KEY','x'*64)
    token=create_access_token(11,22)
    def scope(t):
        return {'headers':[(b'authorization',b'Bearer '+t.encode())]}
    assert _sync_tenant_hint(scope(token))==22
    forged=jwt.encode({'sub':'11','dairy_id':999,'type':'access','exp':4102444800},'y'*64,algorithm='HS256')
    assert _sync_tenant_hint(scope(forged)) is None
    assert _sync_tenant_hint({'headers':[]}) is None
