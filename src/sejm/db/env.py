import os
from logging.config import fileConfig
from pathlib import Path

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import create_engine, pool

from utils.db import build_database_url

_APP_ENV = os.environ.get("APP_ENV", "dev")
load_dotenv(Path(__file__).resolve().parents[3] / f".env.{_APP_ENV}", override=False)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Built directly rather than routed through config.set_main_option(): alembic.Config
# stores option values via configparser, which treats "%" as its own interpolation
# syntax and breaks on a percent-encoded password (e.g. from a "@"/"/" in it).
DATABASE_URL = build_database_url()

# Raw schema is hand-written per migration (op.create_table/op.execute), not
# derived from ORM models - no autogenerate support needed.
target_metadata = None


def run_migrations_offline() -> None:
    context.configure(
        url=DATABASE_URL,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = create_engine(DATABASE_URL, poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
