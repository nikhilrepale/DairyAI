from datetime import date
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, Customer
from app.services.settlements import SettlementService


def test_preview_query_budget_and_equivalence():
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    counts = []
    def count(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith('SELECT'):
            counts.append(statement)
    event.listen(engine, 'before_cursor_execute', count)
    start, end = date(2026, 11, 1), date(2026, 11, 10)
    with Session(engine) as db:
        dairy = Dairy(name='Test', dairy_code='Q422')
        db.add(dairy); db.flush()
        did = dairy.id
        for size in (1, 50, 250):
            existing = db.query(Customer).filter_by(dairy_id=did).count()
            db.add_all([Customer(dairy_id=did, code=str(i), name='Farmer') for i in range(existing, size)])
            db.commit()
            counts.clear()
            result = SettlementService(db, did).term_preview(start, end)
            query_count = len(counts)
            assert len(result['bills']) == size
            if size == 1:
                baseline = query_count
            else:
                assert query_count <= baseline + 2, (baseline, query_count)
            service = SettlementService(db, did)
            expected = [service.customer_preview(c, start, end) for c in db.query(Customer).filter_by(dairy_id=did).order_by(Customer.code)]
            assert result['bills'] == expected
            print(f'{size} farmers: {query_count} SELECTs')
    engine.dispose()


def test_pdf_busy_returns_retryable_error():
    from concurrent.futures import ThreadPoolExecutor
    from app.services.pdf_statements import _PDF_LOCK, _retry_pdf
    from fastapi import HTTPException
    import pytest
    @_retry_pdf
    def render(*, shaping=True):
        return b'pdf'
    with ThreadPoolExecutor(max_workers=1) as executor:
        with _PDF_LOCK:
            with pytest.raises(HTTPException) as exc:
                executor.submit(render).result(timeout=2)
            assert exc.value.status_code == 503
        assert executor.submit(render).result(timeout=2) == b'pdf'
