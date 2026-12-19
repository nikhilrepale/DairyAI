import os
from time import perf_counter
from sqlalchemy.pool import QueuePool
from .request_metrics import current_sql
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase, Session

class MeasuredQueuePool(QueuePool):
    """Measure checkout acquisition including wait, new connect and pre-ping."""
    def connect(self):
        started = perf_counter()
        result = "ok"
        try:
            return super().connect()
        except BaseException:
            result = "error"
            raise
        finally:
            ms = (perf_counter()-started)*1000
            stats = current_sql.get()
            if stats is not None:
                stats.pool_acquire_ms += ms
                stats.pool_acquisitions += 1
            # Import lazily: database and telemetry are initialized together.
            from .telemetry import telemetry
            if telemetry.enabled:
                telemetry.pool_acquisition.record(ms, {"result": result})


url = os.getenv("DATABASE_URL", "sqlite:///./dairyai.db")
if url.startswith("postgres://"):
    url = url.replace("postgres://", "postgresql://", 1)
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {"connect_timeout": 8}
# Keep the pool intentionally small by default; tune with load-test evidence.
pg_pool = ({
    'poolclass': MeasuredQueuePool,
    'pool_size': max(1, min(50, int(os.getenv('DB_POOL_SIZE', '3')))),
    'max_overflow': max(0, min(10, int(os.getenv('DB_MAX_OVERFLOW', '0')))),
    'pool_timeout': max(1, int(os.getenv('DB_POOL_TIMEOUT', '5'))),
    'pool_recycle': 1800,
} if url.startswith('postgresql') else {})
engine = create_engine(url, connect_args=connect_args, pool_pre_ping=True, hide_parameters=True, **pg_pool)
if url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def enable_sqlite_foreign_keys(connection, _):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
class MeasuredSession(Session):
    """Session timings include ORM/transaction work; they may overlap SQL/hold."""
    def _measure(self, method, metric):
        started = perf_counter()
        try:
            return method()
        finally:
            stats = current_sql.get()
            if stats is not None:
                setattr(stats, metric, getattr(stats, metric)+(perf_counter()-started)*1000)

    def commit(self):
        return self._measure(super().commit, 'commit_ms')

    def rollback(self):
        return self._measure(super().rollback, 'rollback_ms')

    def close(self):
        return self._measure(super().close, 'session_close_ms')


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=MeasuredSession)

class Base(DeclarativeBase):
    pass

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def ensure_schema_compatibility(database_engine: Engine = engine):
    """Add nullable columns introduced after a database was first created."""
    inspector = inspect(database_engine)
    if "scan_batches" not in inspector.get_table_names():
        return
    columns = {column["name"] for column in inspector.get_columns("scan_batches")}
    if "image_layout" not in columns:
        with database_engine.begin() as connection:
            connection.execute(text("ALTER TABLE scan_batches ADD COLUMN image_layout JSON"))
