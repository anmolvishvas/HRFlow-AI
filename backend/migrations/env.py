"""Alembic environment (DATABASE §11.1).

Runs as the owner role from DATABASE_MIGRATION_URL. Migrations are written as
explicit SQL, so there is no model metadata and no autogenerate.
A caller (the test suite) may pass a URL in the config instead.
"""

import os

from alembic import context
from sqlalchemy import create_engine, pool


def _migration_url() -> str:
    url = context.config.get_main_option("sqlalchemy.url") or os.environ.get(
        "DATABASE_MIGRATION_URL"
    )
    if not url:
        raise RuntimeError("DATABASE_MIGRATION_URL is not set")
    return url


def run_migrations_online() -> None:
    engine = create_engine(_migration_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(connection=connection, transaction_per_migration=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("Offline (SQL script) migrations are not supported")
run_migrations_online()
