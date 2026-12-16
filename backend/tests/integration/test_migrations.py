"""Migrations apply cleanly and are reversible (DATABASE §11.1)."""

from alembic import command
from alembic.config import Config

from tests.conftest import BACKEND_DIR, DatabaseUrls


def test_migrations_downgrade_to_base_and_upgrade_again(
    database_urls: DatabaseUrls, migrated_database: None
) -> None:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", database_urls.owner.replace("%", "%%"))
    command.downgrade(config, "base")
    command.upgrade(config, "head")
