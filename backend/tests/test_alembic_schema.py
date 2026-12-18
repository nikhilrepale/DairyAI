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
