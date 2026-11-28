"""Non-destructive local smoke checks. Run from backend: python -m scripts.smoke_test"""
import argparse
from sqlalchemy import inspect, text
from app.database import engine
import app.models


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--require-postgres', action='store_true')
    args = p.parse_args()
    if args.require_postgres and engine.url.get_backend_name() != 'postgresql':
        p.error('Expected PostgreSQL but DATABASE_URL is not PostgreSQL')
    with engine.connect() as con:
        con.execute(text('SELECT 1'))
        expected={'dairies','users','dairy_memberships','customers','milk_rate_charts','v3_milk_collections','platform_administrators'}
        actual=set(inspect(con).get_table_names())
        missing=expected-actual
        if missing: raise SystemExit('Missing schema tables: '+', '.join(sorted(missing)))
        dairies=con.execute(text('SELECT count(*) FROM dairies')).scalar_one()
    print(f'Database OK | core tables OK | dairies={dairies}')

if __name__=='__main__': main()
