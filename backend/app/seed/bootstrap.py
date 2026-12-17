"""The first Super Admin, for every environment: `python -m app.seed.bootstrap`
(DATABASE §11.2; API §12; DB-14).

Reads `BOOTSTRAP_SUPERADMIN_EMAIL` and `BOOTSTRAP_SUPERADMIN_PASSWORD`. The
account is created with the platform role through a SECURITY DEFINER function
that refuses once any Super Admin exists, so running it again changes nothing.
The password is temporary: the Super Admin must change it at first sign-in.
"""

import asyncio
import uuid

import structlog
from sqlalchemy import text

from app.core import audit
from app.core.audit import SYSTEM_ACTOR
from app.core.config import BootstrapSettings, get_settings
from app.core.db import PlatformDatabase, create_platform_database
from app.core.logging import configure_logging
from app.core.security import hash_password, password_issue


class BootstrapRefused(Exception):
    """The bootstrap password breaks the password policy (FR-AUTH-01)."""


async def bootstrap_super_admin(
    platform_db: PlatformDatabase, *, email: str, password: str
) -> uuid.UUID | None:
    """Create the first Super Admin; None if one exists or the email is taken."""
    issue = password_issue(password)
    if issue is not None:
        raise BootstrapRefused(f"BOOTSTRAP_SUPERADMIN_PASSWORD is not acceptable: {issue.value}")
    async with platform_db.transaction() as session:
        user_id: uuid.UUID | None = (
            await session.execute(
                text("SELECT auth_bootstrap_platform_admin(:email, :password_hash)"),
                {"email": email, "password_hash": hash_password(password)},
            )
        ).scalar_one()
        if user_id is not None:
            # A platform event: no organisation, so only the platform role sees it.
            await audit.record(
                session,
                actor=SYSTEM_ACTOR,
                action="auth.super_admin.bootstrap",
                entity_type="user",
                entity_id=user_id,
            )
    return user_id


async def main() -> None:
    settings = get_settings()
    configure_logging(settings)
    bootstrap = BootstrapSettings()
    platform_db = create_platform_database(settings)
    try:
        user_id = await bootstrap_super_admin(
            platform_db,
            email=bootstrap.bootstrap_superadmin_email,
            password=bootstrap.bootstrap_superadmin_password.get_secret_value(),
        )
    finally:
        await platform_db.dispose()
    log = structlog.get_logger("bootstrap")
    if user_id is None:
        log.info("super_admin_not_created", reason="a Super Admin exists or the email is taken")
    else:
        log.info("super_admin_created", user_id=str(user_id))


if __name__ == "__main__":
    asyncio.run(main())
