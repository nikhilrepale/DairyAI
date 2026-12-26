"""Low-cost, privacy-conscious API request monitoring to stdout/stderr.

Docker Compose and Render capture stdout. Request bodies, authorization headers,
query strings (including farmer invitation tokens), cookies and passwords are
never logged. No DB tables, external services, or periodic monitoring jobs.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import time
import traceback
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

RELEASE = "509"
from .request_metrics import RequestSQL, current_sql
_log = logging.getLogger("dairyai.api")
if not _log.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(handler)
_log.setLevel(logging.INFO)
_log.propagate = False


def _mode() -> str:
    choice = os.getenv("DAIRYAI_API_LOG_REQUESTS", "errors").strip().lower()
    return choice if choice in {"errors", "all", "off"} else "errors"


def _slow_threshold() -> int:
    try:
        return max(100, min(int(os.getenv("DAIRYAI_API_SLOW_MS", "1500")), 120000))
    except ValueError:
        return 1500


def _safe_path(request: Request) -> str:
    # Prefer the declared route template over actual IDs and resource names.
    route = request.scope.get("route")
    path = getattr(route, "path", None) or request.scope.get("dairyai_admission_route") or "{unmatched}"
    path = re.sub(r"[a-fA-F0-9]{32,}", "{id}", str(path))
    return path[:200]  # No query strings, credentials, or URL fragments.


def _emit(status: int, method: str, path: str, elapsed: float, request_id: str, *, exception_type: str | None = None, stacktrace: str | None = None, farmer_session_reason: str | None = None) -> None:
    from .telemetry import telemetry
    telemetry.record(method, path, status, elapsed)
    mode = _mode()
    if mode == "off" or (mode == "errors" and exception_type is None and farmer_session_reason is None and status < 400 and elapsed < _slow_threshold() and path != "/api/auth/login"):
        return
    level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
    event = {
        "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "level": logging.getLevelName(level),
        "event": "api_request",
        "release": RELEASE,
        "request_id": request_id,
        "method": method,
        "route": path,
        "status": status,
        "duration_ms": round(elapsed, 2),
    }
    stats = current_sql.get()
    if stats is not None:
        event.update(sql_query_count=stats.count, sql_select_count=stats.selects,
                     sql_duration_ms=round(stats.milliseconds, 2),
                     admission_wait_ms=round(stats.admission_ms, 2),
                     admission_kind=stats.admission_kind,
                     pool_acquire_ms=round(stats.pool_acquire_ms, 2),
                     pool_acquisitions=stats.pool_acquisitions,
                     pool_hold_ms=round(stats.pool_hold_ms, 2),
                     pool_hold_max_ms=round(stats.pool_hold_max_ms, 2),
                     commit_ms=round(stats.commit_ms, 2),
                     password_verify_ms=round(stats.password_verify_ms, 2),
                     rollback_ms=round(stats.rollback_ms, 2),
                     session_close_ms=round(stats.session_close_ms, 2),
                     response_start_ms=round(stats.response_start_ms, 2))
        if stats.rejection_reason:
            event["rejection_reason"] = stats.rejection_reason
    if farmer_session_reason in {'missing_cookie','unknown_cookie','expired','revoked',
                                 'phone_changed','account_inactive','dairy_inactive','explicit_logout','cookie_repaired'}:
        event["farmer_session_reason"] = farmer_session_reason
    if exception_type:
        event["exception_type"] = exception_type
    if stacktrace:
        event["stacktrace"] = stacktrace
    _log.log(level, json.dumps(event, ensure_ascii=False, separators=(",", ":")))


def _safe_trace(exc: Exception) -> str | None:
    # Never serialize exception messages, source lines, locals or SQL parameters.
    if os.getenv("DAIRYAI_LOG_TRACEBACKS", "1") != "1":
        return None
    frames = traceback.extract_tb(exc.__traceback__, limit=40)
    return "\n".join([f"{Path(f.filename).name}:{f.lineno} in {f.name}" for f in frames] + [type(exc).__name__])


class RequestMonitoring:
    """ASGI boundary: record after response and dependency cleanup, not headers."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or not scope.get('path', '').startswith('/api/'):
            return await self.app(scope, receive, send)
        from contextlib import nullcontext
        from opentelemetry.trace import Status, StatusCode
        from .telemetry import telemetry
        request = Request(scope, receive)
        started = time.perf_counter()
        request_id = uuid4().hex[:16]
        status = 500
        response_started = False
        exception = None
        stats = RequestSQL()
        token = current_sql.set(stats)
        context = telemetry.tracer.start_as_current_span("api.request", record_exception=False, set_status_on_exception=False) if telemetry.enabled else nullcontext()

        async def tracked_send(message):
            nonlocal response_started, status
            if message['type'] == 'http.response.start':
                status = message['status']
                response_started = True
                stats.response_start_ms = (time.perf_counter()-started)*1000
                message = {**message, 'headers': [(k,v) for k,v in message.get('headers', []) if k.lower()!=b'x-request-id'] +
                           [(b'x-request-id',request_id.encode())]}
            await send(message)

        try:
            with context as span:
                try:
                    await self.app(scope, receive, tracked_send)
                except Exception as exc:
                    exception = exc
                    if response_started:
                        raise
                    await JSONResponse(status_code=500, content={"detail":"Internal server error","request_id":request_id})(scope,receive,tracked_send)
                finally:
                    path = _safe_path(request)
                    if span is not None:
                        span.update_name(request.method+" "+path)
                        span.set_attribute("http.response.status_code", status)
                        if status >= 500 or exception is not None:
                            span.set_status(Status(StatusCode.ERROR))
                    _emit(status, request.method, path, (time.perf_counter()-started)*1000, request_id,
                          exception_type=type(exception).__name__ if exception else None,
                          stacktrace=_safe_trace(exception) if exception else None,
                          farmer_session_reason=scope.get("dairyai_farmer_session_reason"))
        finally:
            current_sql.reset(token)


def install_api_monitoring(app: FastAPI) -> None:
    from .telemetry import telemetry
    app.add_event_handler("startup", telemetry.start)
    app.add_event_handler("shutdown", telemetry.stop)
    app.add_middleware(RequestMonitoring)
