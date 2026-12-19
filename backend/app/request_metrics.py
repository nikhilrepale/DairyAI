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

current_sql: ContextVar[RequestSQL | None] = ContextVar('current_sql', default=None)
