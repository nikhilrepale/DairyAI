from pathlib import Path
from sqlalchemy import Column, Integer, MetaData, String, Table, create_engine
from scripts.copy_sqlite_to_postgres import serial_integer_pk
from scripts import copy_sqlite_to_postgres as migrator
import pytest


def test_only_integer_generated_ids_are_treated_as_pg_sequences():
    meta = MetaData()
    auto=Table('auto',meta,Column('id',Integer,primary_key=True))
    opaque=Table('opaque',meta,Column('id',String(36),primary_key=True))
    disabled=Table('disabled',meta,Column('id',Integer,primary_key=True,autoincrement=False))
    assert serial_integer_pk(auto)=='id'
    assert serial_integer_pk(opaque) is None
    assert serial_integer_pk(disabled) is None


def test_migration_refuses_non_postgres_database(tmp_path, monkeypatch):
    legacy=tmp_path/'sample.db'
    legacy.write_bytes(b'test')
    local_engine=create_engine("sqlite://")
    monkeypatch.setattr(migrator, "engine", local_engine)
    try:
        with pytest.raises(ValueError, match='must be PostgreSQL'):
            migrator.execute_copy(legacy,execute=False,confirm='')
    finally:
        local_engine.dispose()
