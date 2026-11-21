"""Read-only schema diagnostic for the V3.8 farmer editor.

Run from backend/: python scripts/verify_upgrade_v38.py
"""
from pathlib import Path
import os
import sys
from sqlalchemy import inspect, text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.database import engine  # noqa: E402

print('Current working directory:', Path.cwd())
print('DATABASE_URL set:', bool(os.getenv('DATABASE_URL')))
print('SQLAlchemy database:', engine.url.render_as_string(hide_password=True))
if engine.url.get_backend_name() == 'sqlite':
    print('SQLite file:', Path(engine.url.database or '').resolve())
with engine.connect() as connection:
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    if 'alembic_version' in tables:
        print('Recorded revision(s):', [v[0] for v in connection.execute(text('SELECT version_num FROM alembic_version'))])
    else:
        print('Recorded revision: none (alembic_version missing)')
    print('V3 collections exist:', 'v3_milk_collections' in tables)
    print('Customers table exists:', 'customers' in tables)
    has_whatsapp = 'customers' in tables and 'whatsapp_phone' in {
        c['name'] for c in inspector.get_columns('customers')
    }
    print('customers.whatsapp_phone exists:', bool(has_whatsapp))
    if not has_whatsapp:
        print('Action: BACK UP database, then from this backend folder run: python -m alembic upgrade head')
        sys.exit(2)
print('V3.8 schema check passed.')
