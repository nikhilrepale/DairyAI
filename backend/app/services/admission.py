"""Small, process-local admission gates. Deploy a single Uvicorn worker."""
from collections import OrderedDict
import os
from threading import Lock, BoundedSemaphore
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

_rate_lock = Lock()
_buckets = OrderedDict()
# All report generation (including legacy synchronous routes) shares this gate.
report_slot = BoundedSemaphore(1)


def sync_rate_limit(dairy_id, user_id):
    # Bound memory; no per-device or tenant identifiers are emitted to telemetry.
    now = monotonic()
    burst = max(2, int(os.getenv('MILK_SYNC_BURST', '20')))
    interval = max(0.1, float(os.getenv('MILK_SYNC_INTERVAL_SECONDS', '1')))
    key = (dairy_id, user_id)
    with _rate_lock:
        previous, tokens = _buckets.get(key, (now, float(burst)))
        tokens = min(burst, tokens + (now - previous) / interval)
        _buckets[key] = (now, max(0, tokens-1) if tokens >= 1 else tokens)
        _buckets.move_to_end(key)
        if len(_buckets) > 1024:
            _buckets.popitem(last=False)
    if tokens < 1:
        raise HTTPException(429, 'Synchronization rate limit; retry later',
                            headers={'Retry-After': str(max(1, int(interval)+1))})


def install_admission(app):
    import re
    sync_slots = BoundedSemaphore(max(1, int(os.getenv('MILK_SYNC_CONCURRENCY', '1'))))
    # Gate before DB-backed authentication to protect the tiny pool.
    sync_paths = {'/api/v3/collector/collections/batch', '/api/v3/collector/collections/reconcile',
                  '/api/v3/owner/workflow/manual/batch'}
    legacy_reports = re.compile(r'^/api/(?:v2/billing/\d+/(?:bills\.pdf|settlement\.xlsx)|'
                                r'v2/bank/billing/\d+/export|v2/payroll/runs/\d+/bank\.xlsx|'
                                r'v3/farmer/(?:bills|advance-request)\.pdf)$')

    @app.middleware('http')
    async def admission(request: Request, call_next):
        path = request.scope['path']
        # ASGI scheduling avoids a thread waiting on a semaphore.
        slot = sync_slots if path in sync_paths else report_slot if legacy_reports.match(path) else None
        if slot and not slot.acquire(blocking=False):
            request.scope['dairyai_admission_route'] = path if path in sync_paths else re.sub(r'/\d+/', '/{id}/', path)
            return JSONResponse({'detail': 'Server busy; retry later'}, status_code=503,
                                headers={'Retry-After': '3', 'Cache-Control': 'no-store'})
        try:
            return await call_next(request)
        finally:
            if slot:
                slot.release()

    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def temporary_database_error(_request, _exc):
        return JSONResponse({'detail': 'Database temporarily unavailable'}, status_code=503,
                            headers={'Retry-After': '5', 'Cache-Control': 'no-store'})
