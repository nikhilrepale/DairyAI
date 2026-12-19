"""Bounded process-local admission. Deploy a single Uvicorn worker."""
from collections import OrderedDict, deque
from dataclasses import dataclass
import asyncio
import os
import re
from threading import Lock, BoundedSemaphore
from time import monotonic

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError, TimeoutError as PoolTimeout

from ..request_metrics import current_sql

_rate_lock = Lock()
_buckets = OrderedDict()
# All report generation (including legacy synchronous routes) shares this gate.
report_slot = BoundedSemaphore(1)


def sync_rate_limit(dairy_id, user_id):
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
        _reason('sync_rate_limit')
        raise HTTPException(429, 'Synchronization rate limit; retry later',
                            headers={'Retry-After': str(max(1, int(interval)+1))})


def _reason(reason):
    stats = current_sql.get()
    if stats is not None:
        stats.rejection_reason = reason


def _int_env(name, default, low, high):
    return max(low, min(high, int(os.getenv(name, str(default)))))


@dataclass(eq=False)
class _Waiter:
    kind: str
    future: asyncio.Future
    granted: bool = False


class AdmissionGate:
    """FIFO among eligible requests; no threads or DB sessions while waiting.

    A write cannot consume the last read-reserved slot. Reads may use all slots.
    This is a request budget, not a physical connection reservation. Work using
    extra connections or outside the gate can still create pool contention.
    """
    def __init__(self, capacity, reserve, sync_limit, max_waiters, wait_seconds):
        self.capacity = capacity
        self.write_limit = max(1, capacity - reserve)
        self.sync_limit = min(sync_limit, self.write_limit)
        self.max_waiters = max_waiters
        self.wait_seconds = wait_seconds
        self.active = self.writes = self.syncs = 0
        self.waiters = deque()

    def _eligible(self, kind):
        return (self.active < self.capacity
                and (kind == 'read' or self.writes < self.write_limit)
                and (kind != 'sync' or self.syncs < self.sync_limit))

    def _take(self, kind):
        self.active += 1
        self.writes += kind != 'read'
        self.syncs += kind == 'sync'

    def _dispatch(self):
        for waiter in list(self.waiters):
            if self._eligible(waiter.kind):
                self.waiters.remove(waiter)
                self._take(waiter.kind)
                waiter.granted = True
                waiter.future.set_result(True)

    def release(self, kind):
        self.active -= 1
        self.writes -= kind != 'read'
        self.syncs -= kind == 'sync'
        self._dispatch()

    async def acquire(self, kind):
        self._dispatch()
        if self._eligible(kind):
            self._take(kind)
            return True, 'accepted'
        if len(self.waiters) >= self.max_waiters:
            return False, 'queue_full'
        if self.wait_seconds <= 0:
            return False, 'busy'
        waiter = _Waiter(kind, asyncio.get_running_loop().create_future())
        self.waiters.append(waiter)
        try:
            await asyncio.wait_for(asyncio.shield(waiter.future), self.wait_seconds)
            return True, 'accepted'
        except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
            # A release may race the deadline/cancellation after granting.
            if waiter.granted:
                self.release(kind)
            else:
                self.waiters.remove(waiter)
                waiter.future.cancel()
            if isinstance(exc, asyncio.CancelledError):
                raise
            return False, 'wait_timeout'


SYNC_PATHS = {'/api/v3/collector/collections/batch', '/api/v3/collector/collections/reconcile',
              '/api/v3/owner/workflow/manual/batch'}
LEGACY_REPORTS = re.compile(r'^/api/(?:v2/billing/\d+/(?:bills\.pdf|settlement\.xlsx)|'
                            r'v2/bank/billing/\d+/export|v2/payroll/runs/\d+/bank\.xlsx|'
                            r'v3/farmer/(?:bills|advance-request)\.pdf)$')


class AdmissionMiddleware:
    def __init__(self, app, gate):
        self.app, self.gate = app, gate

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        method = scope.get('method', '')
        if (scope['type'] != 'http' or not path.startswith('/api/')
                or path in ('/api/health', '/api/version') or method == 'OPTIONS'):
            return await self.app(scope, receive, send)
        legacy_report = bool(LEGACY_REPORTS.match(path))
        kind = ('sync' if path in SYNC_PATHS else 'report' if legacy_report
                else 'read' if method in ('GET', 'HEAD') else 'write')
        started = monotonic()
        accepted, reason = await self.gate.acquire(kind)
        stats = current_sql.get()
        if stats is not None:
            stats.admission_ms = (monotonic()-started)*1000
            stats.admission_kind = kind
        if not accepted:
            _reason(reason)
            scope['dairyai_admission_route'] = path if kind == 'sync' else '{admission-' + kind + '}'
            return await self.busy(scope, receive, send)
        report_acquired = False
        try:
            if legacy_report:
                report_acquired = report_slot.acquire(blocking=False)
                if not report_acquired:
                    _reason('report_busy')
                    scope['dairyai_admission_route'] = re.sub(r'/\d+/', '/{id}/', path)
                    return await self.busy(scope, receive, send)
            await self.app(scope, receive, send)
        finally:
            if report_acquired:
                report_slot.release()
            self.gate.release(kind)

    @staticmethod
    async def busy(scope, receive, send):
        await JSONResponse({'detail': 'Server busy; retry later'}, status_code=503,
                           headers={'Retry-After': '3', 'Cache-Control': 'no-store'})(scope, receive, send)


def install_admission(app):
    # Match the normal pool, not overflow; an explicit smaller request budget
    # is useful for controlled staging experiments.
    pool = _int_env('DB_POOL_SIZE', 3, 1, 50)
    capacity = _int_env('API_DB_CONCURRENCY', pool, 1, pool)
    reserve = _int_env('API_READ_RESERVE', 1, 0, max(0, capacity-1))
    gate = AdmissionGate(capacity, reserve, _int_env('MILK_SYNC_CONCURRENCY', 2, 1, capacity),
                         _int_env('API_ADMISSION_MAX_WAITERS', 16, 0, 100),
                         max(0, min(5, float(os.getenv('API_ADMISSION_WAIT_SECONDS', '1.5')))))
    app.state.admission_gate = gate
    app.add_middleware(AdmissionMiddleware, gate=gate)

    @app.exception_handler(PoolTimeout)
    async def pool_timeout(_request: Request, _exc: PoolTimeout):
        _reason('pool_timeout')
        return JSONResponse({'detail': 'Database temporarily unavailable'}, status_code=503,
                            headers={'Retry-After': '5', 'Cache-Control': 'no-store'})

    @app.exception_handler(OperationalError)
    async def temporary_database_error(_request: Request, _exc: OperationalError):
        _reason('database_unavailable')
        return JSONResponse({'detail': 'Database temporarily unavailable'}, status_code=503,
                            headers={'Retry-After': '5', 'Cache-Control': 'no-store'})
