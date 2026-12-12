from datetime import date
from decimal import Decimal
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session
from app.database import Base
from app.models import Dairy, Customer, LedgerEntry
from app.services.ledger import LedgerService

def test_batch_ledger_idempotency_and_query_budget():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        dairy = Dairy(name="Test", dairy_code="Q424")
        db.add(dairy); db.flush()
        did = dairy.id
        farmers = [Customer(dairy_id=did, code=str(i), name="Farmer") for i in range(250)]
        db.add_all(farmers); db.flush()
        ids = [f.id for f in farmers]
        calls = []
        def count(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                calls.append(statement)
        event.listen(engine, "before_cursor_execute", count)
        postings = [(fid, "anamat_withheld", Decimal("-1.25"), "test", f"test-{fid}", date(2026, 11, 10)) for fid in ids]
        service = LedgerService(db, did)
        service.post_many(postings + postings[:1])
        db.flush()
        assert len(calls) == 2
        service.post_many(postings)
        db.flush()
        assert db.query(LedgerEntry).filter_by(dairy_id=did).count() == 250
    engine.dispose()
