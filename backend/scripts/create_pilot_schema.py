"""One-time empty-PostgreSQL schema initializer ONLY until real Alembic migrations are supplied.

Not a migration engine. Never use on populated or shared production databases.
Usage (from /srv/backend on Render Shell): python -m scripts.create_pilot_schema --apply
"""
import argparse
from sqlalchemy import inspect
from app.database import Base, engine
import app.models  # registers metadata, no optional imports


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    if engine.url.get_backend_name() != 'postgresql':
        p.error('Refusing: DATABASE_URL must be PostgreSQL')
    names = set(inspect(engine).get_table_names(schema='public'))
    if names:
        p.error('Refusing: database public schema is not empty: ' + ', '.join(sorted(names)[:12]))
    wanted = set(Base.metadata.tables)
    print(f'EMPTY PostgreSQL database; {len(wanted)} application tables planned')
    if not a.apply:
        print('DRY RUN. Run again with --apply to create one-time baseline.')
        return
    Base.metadata.create_all(bind=engine)
    after = set(inspect(engine).get_table_names(schema='public'))
    missing = wanted - after
    if missing:
        raise SystemExit('ERROR: Missing tables: '+', '.join(sorted(missing)))
    print(f'Created {len(wanted)} tables. Capture this schema as Alembic baseline before future model changes.')


if __name__=='__main__': main()
