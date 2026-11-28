"""Read-only verification before stamping an existing PostgreSQL schema.

ONLY use on a database previously initialized from these exact SQLAlchemy models.
Does not create, delete, or modify any records, nor automatically stamp.

    python -m scripts.verify_alembic_baseline
    alembic -c alembic.ini stamp 0001_initial

Run the stamp only if this verifier reports an exact schema match, a backup
exists, and the database has not already been assigned an Alembic revision.
"""
import sys
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from app.database import Base, engine
import app.models  # noqa F401


def verify():
    if engine.url.get_backend_name() != "postgresql":
        raise RuntimeError("Only existing PostgreSQL databases can be adopted")
    with engine.connect() as connection:
        inspector = inspect(connection)
        actual = set(inspector.get_table_names(schema='public'))
        if 'alembic_version' in actual:
            raise RuntimeError("alembic_version already exists; use 'alembic current' instead")
        expected = set(Base.metadata.tables)
        if actual != expected:
            raise RuntimeError(
                "Tables differ: missing=" + repr(sorted(expected - actual)) +
                "; extra=" + repr(sorted(actual - expected))
            )
        migration_context = MigrationContext.configure(
            connection,
            opts={"compare_type": True, "compare_server_default": True},
        )
        changes = compare_metadata(migration_context, Base.metadata)
        if changes:
            # Do not print any customer records; schema object descriptions only.
            raise RuntimeError(
                f"Schema differs from models ({len(changes)} changes). "
                "Do not stamp; review with a database administrator. "
                + repr([str(change)[:260] for change in changes[:8]])
            )
        print(f"VERIFIED: existing schema matches all {len(expected)} model tables.")
        print("After a confirmed backup, run: alembic -c alembic.ini stamp 0001_initial")


if __name__ == "__main__":
    try:
        verify()
    except Exception as err:
        print('Baseline verification FAILED:', err, file=sys.stderr)
        sys.exit(1)
