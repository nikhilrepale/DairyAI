"""Conservative migration of a current-schema DairyAI SQLite database to EMPTY PostgreSQL.

Run only after backing up the source and creating the *same* target schema.
The entire data copy runs in one target transaction. No schema changes are made.
Dry-run: python -m scripts.copy_sqlite_to_postgres --sqlite /path/to/dairyai.db
Execute: python -m scripts.copy_sqlite_to_postgres --sqlite /path/to/dairyai.db \\
    --execute --confirm EMPTY_DESTINATION
"""
from __future__ import annotations

import argparse
from pathlib import Path
from sqlalchemy import Integer, create_engine, inspect, select, text
from app.database import Base, engine
import app.models  # registers model metadata


def serial_integer_pk(table) -> str | None:
    """Only generated, single-column integer PKs can own PostgreSQL sequences."""
    keys = list(table.primary_key.columns)
    if len(keys) != 1 or not isinstance(keys[0].type, Integer):
        return None
    if keys[0].autoincrement is False:
        return None
    return keys[0].name


def execute_copy(sqlite_path: Path, *, execute: bool, confirm: str) -> dict[str, int]:
    if engine.url.get_backend_name() != 'postgresql':
        raise ValueError('DATABASE_URL must be PostgreSQL, not SQLite')
    if execute and confirm != 'EMPTY_DESTINATION':
        raise ValueError('Must explicitly pass --confirm EMPTY_DESTINATION')
    path = sqlite_path.expanduser().resolve()
    if not path.is_file() or not path.stat().st_size:
        raise ValueError('Source SQLite database not found or is empty')
    source = create_engine('sqlite:///' + str(path))
    try:
        s_inspector, d_inspector = inspect(source), inspect(engine)
        tables = list(Base.metadata.sorted_tables)
        expected = {t.name for t in tables}
        src_tables = set(s_inspector.get_table_names())
        dst_tables = set(d_inspector.get_table_names())
        if expected - src_tables:
            raise ValueError('SQLite schema is missing tables: ' + ', '.join(sorted(expected-src_tables)))
        if expected - dst_tables:
            raise ValueError('PostgreSQL schema is missing tables: ' + ', '.join(sorted(expected-dst_tables)))
        # Never silently omit a financial column introduced after the source schema.
        for table in tables:
            src_cols = {c['name'] for c in s_inspector.get_columns(table.name)}
            dst_cols = {c['name'] for c in d_inspector.get_columns(table.name)}
            model_cols = {c.name for c in table.columns}
            if src_cols != model_cols or dst_cols != model_cols:
                raise ValueError(f'{table.name}: source, destination and current model column sets differ; migrate schema first')

        with source.connect() as s, engine.connect() as d:
            counts = {}
            for table in tables:
                src_count = s.execute(select(text('COUNT(*)')).select_from(table)).scalar_one()
                dst_count = d.execute(select(text('COUNT(*)')).select_from(table)).scalar_one()
                if dst_count:
                    raise ValueError(f'Destination table {table.name} contains {dst_count} rows; refusing overwrite')
                counts[table.name] = src_count
        if not execute:
            return counts

        with source.connect() as s, engine.begin() as d:
            # Check again *inside* the transaction. Use only on a database with no writers.
            for table in tables:
                if d.execute(select(text('COUNT(*)')).select_from(table)).scalar_one():
                    raise ValueError(f'Destination became nonempty: {table.name}')
            for table in tables:
                records = s.execute(select(table))
                while True:
                    chunk = records.fetchmany(250)
                    if not chunk:
                        break
                    d.execute(table.insert(), [dict(r._mapping) for r in chunk])
            # pg_get_serial_sequence returns NULL for non-serial IDs. Avoid setval(NULL).
            for table in tables:
                pk = serial_integer_pk(table)
                if not pk:
                    continue
                seq = d.execute(text('SELECT pg_get_serial_sequence(:table_name, :col)'),
                                {'table_name': 'public."' + table.name + '"', 'col': pk}).scalar_one()
                if seq:
                    maximum = d.execute(select(table.c[pk]).order_by(table.c[pk].desc()).limit(1)).scalar_one_or_none()
                    d.execute(text('SELECT setval(CAST(:seq AS regclass), :next_value, :called)'),
                              {'seq': seq, 'next_value': int(maximum) if maximum is not None else 1,
                               'called': maximum is not None})
            for table in tables:
                copied_count = d.execute(select(text('COUNT(*)')).select_from(table)).scalar_one()
                if copied_count != counts[table.name]:
                    raise ValueError(f'Copy verification failed for {table.name}')
        return counts
    finally:
        source.dispose()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sqlite', type=Path, required=True)
    p.add_argument('--execute', action='store_true')
    p.add_argument('--confirm', default='')
    a = p.parse_args()
    try:
        result = execute_copy(a.sqlite, execute=a.execute, confirm=a.confirm)
    except ValueError as e:
        p.error(str(e))
    print('Current-schema source rows:')
    for table, count in result.items():
        if count:
            print(f'  {table}: {count}')
    print('Migration completed; verify per-dairy balances and logins before go-live.'
          if a.execute else 'DRY RUN: no data copied. Back up both databases before --execute.')


if __name__ == '__main__':
    main()
