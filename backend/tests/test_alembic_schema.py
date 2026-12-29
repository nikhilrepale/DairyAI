"""Regression coverage for the initial immutable database migration."""
import os
from pathlib import Path
import subprocess
import sys
from sqlalchemy import create_engine, inspect
from alembic.config import Config
from alembic.script import ScriptDirectory
from app.database import Base
import app.models  # noqa F401

BACKEND = Path(__file__).resolve().parents[1]


def run_alembic(database_url, *args):
    env = dict(os.environ, DATABASE_URL=database_url, DAIRYAI_ENV='test')
    p = subprocess.run(
        [sys.executable, '-m', 'alembic', '-c', 'alembic.ini', *args],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=80,
    )
    assert p.returncode == 0, f'{args}\n{p.stdout}\n{p.stderr}'
    return p.stdout + p.stderr


def test_initial_versioned_schema_and_repeated_upgrade(tmp_path):
    sqlite_url = 'sqlite:///' + str(tmp_path / 'migrations.db')
    run_alembic(sqlite_url, 'upgrade', 'head')
    engine = create_engine(sqlite_url)
    try:
        actual = set(inspect(engine).get_table_names())
        assert actual == set(Base.metadata.tables) | {'alembic_version'}
        with engine.connect() as conn:
            from sqlalchemy import text
            config = Config(str(BACKEND / 'alembic.ini'))
            config.set_main_option('script_location', str(BACKEND / 'migrations'))
            head = ScriptDirectory.from_config(config).get_current_head()
            assert conn.execute(text('select version_num from alembic_version')).scalar_one() == head
    finally:
        engine.dispose()
    # Important: upgrade is idempotent; no duplicate CREATE TABLE operations.
    run_alembic(sqlite_url, 'upgrade', 'head')
    run_alembic(sqlite_url, 'check')


def test_existing_register_bill_and_message_survive_upgrade(tmp_path):
    """v535 has no new revision; existing rows and payment snapshots stay exact."""
    from datetime import date
    from decimal import Decimal
    from sqlalchemy.orm import Session
    from app.models import (Dairy, User, Customer, BillingPeriod, CustomerBill,
                            FeedSale, V3MilkCollection, V3Notification, V3OutboxEvent)
    import sqlite3

    path = tmp_path / 'existing.db'
    url = 'sqlite:///' + str(path)
    run_alembic(url, 'upgrade', 'head')
    engine = create_engine(url)
    day = date(2026, 12, 20)
    with Session(engine) as db:
        dairy = Dairy(dairy_code='V535TEST', name='Synthetic dairy')
        user = User(name='Synthetic owner', email='v535@example.invalid', password_hash='fixture')
        db.add_all([dairy, user]); db.flush()
        farmer = Customer(dairy_id=dairy.id, code='1', name='Synthetic farmer')
        term = BillingPeriod(dairy_id=dairy.id, start_date=day.replace(day=11),
                             end_date=day, status='FINALIZED')
        db.add_all([farmer, term]); db.flush()
        bill = CustomerBill(dairy_id=dairy.id, customer_id=farmer.id, period_id=term.id,
                            milk_amount=420, feed_amount=100, advance_principal=0,
                            advance_interest=0, anamat_amount=0, payable=320,
                            snapshot={'final_payable':'320.00','milk_amount':'420.00'},
                            created_by=user.id)
        db.add(bill); db.flush()
        row = V3MilkCollection(dairy_id=dairy.id, farmer_id=farmer.id, collector_id=user.id,
            collection_date=day, shift='morning', milk_type='cow', quantity_litres=Decimal('10.125'),
            client_request_id='v535-existing-milk', state='PRICED', delivery_state='SENT',
            settled_bill_id=bill.id)
        sale = FeedSale(dairy_id=dairy.id, customer_id=farmer.id, sale_date=day,
            total_amount=600, received_amount=500, payment_mode='CASH',
            notice_state='SENT', idempotency_key='v535-existing-feed', payload_hash='fixture', created_by=user.id)
        db.add_all([row, sale]); db.flush()
        note = V3Notification(dairy_id=dairy.id, farmer_id=farmer.id, collection_id=row.id,
                              kind='EARNINGS_SENT_V1', title='Fixture', message='Existing receipt')
        db.add(note); db.flush()
        db.add(V3OutboxEvent(dairy_id=dairy.id, notification_id=note.id, event_type=note.kind))
        db.commit()
    engine.dispose()

    def dump():
        with sqlite3.connect(path) as connection:
            return tuple(connection.iterdump())
    before = dump()
    run_alembic(url, 'upgrade', 'head')
    assert dump() == before
