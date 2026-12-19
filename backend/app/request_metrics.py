"""Request-local SQL accounting; no SQL text, parameters or extra DB queries."""
from contextvars import ContextVar
from dataclasses import dataclass

@dataclass
class RequestSQL:
    count: int = 0
    selects: int = 0
    milliseconds: float = 0.0
    admission_ms: float = 0.0
    admission_kind: str = ""
    rejection_reason: str = ""
    pool_acquire_ms: float = 0.0
    pool_acquisitions: int = 0
    pool_hold_ms: float = 0.0
    pool_hold_max_ms: float = 0.0
    commit_ms: float = 0.0
    password_verify_ms: float = 0.0
    rollback_ms: float = 0.0
    session_close_ms: float = 0.0
    response_start_ms: float = 0.0

current_sql: ContextVar[RequestSQL | None] = ContextVar('current_sql', default=None)
