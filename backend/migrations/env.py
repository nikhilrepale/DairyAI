"""DairyAI Alembic environment. Uses the SAME DATABASE_URL as FastAPI."""
from logging.config import fileConfig
from alembic import context
from app.database import Base, engine
import app.models  # noqa: F401 - register all mapped tables

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)
target_metadata = Base.metadata


def run_migrations_offline():
    context.configure(
        url=engine.url.render_as_string(hide_password=False),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    with engine.connect() as connection:
        # SQLite batch table rebuilds require foreign keys disabled on this
        # migration connection only. Validate all references before committing.
        sqlite = connection.dialect.name == "sqlite"
        if sqlite:
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
            if sqlite and connection.exec_driver_sql("PRAGMA foreign_key_check").first():
                raise RuntimeError("Migration left invalid foreign key references")

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
