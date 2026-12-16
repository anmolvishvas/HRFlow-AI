"""SQL for the auth module's tables (DATABASE §5.1).

`refresh_tokens` is reached only through the SECURITY DEFINER functions in
DATABASE §8.5, which also work before a tenant context exists.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class LoginCandidate:
    id: uuid.UUID
    organisation_id: uuid.UUID | None
    password_hash: str | None


@dataclass(frozen=True, slots=True)
class StoredRefreshToken:
    id: uuid.UUID
    organisation_id: uuid.UUID | None
    user_id: uuid.UUID
    family_id: uuid.UUID
    expires_at: datetime
    revoked_at: datetime | None


async def user_by_email(session: AsyncSession, email: str) -> LoginCandidate | None:
    row = (
        await session.execute(
            text("SELECT id, organisation_id, password_hash FROM auth_user_by_email(:email)"),
            {"email": email},
        )
    ).one_or_none()
    return LoginCandidate(row.id, row.organisation_id, row.password_hash) if row else None


async def refresh_token_by_hash(
    session: AsyncSession, token_hash: bytes
) -> StoredRefreshToken | None:
    row = (
        await session.execute(
            text("""
                SELECT id, organisation_id, user_id, family_id, expires_at, revoked_at
                FROM auth_refresh_token(:token_hash)
            """),
            {"token_hash": token_hash},
        )
    ).one_or_none()
    if row is None:
        return None
    return StoredRefreshToken(
        row.id, row.organisation_id, row.user_id, row.family_id, row.expires_at, row.revoked_at
    )


async def issue_refresh_token(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    token_hash: bytes,
    expires_at: datetime,
    user_agent: str | None,
) -> uuid.UUID | None:
    token_id: uuid.UUID | None = (
        await session.execute(
            text("SELECT auth_issue_refresh_token(:user_id, :token_hash, :expires_at, :ua)"),
            {
                "user_id": user_id,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "ua": user_agent,
            },
        )
    ).scalar_one()
    return token_id


async def rotate_refresh_token(
    session: AsyncSession,
    *,
    old_id: uuid.UUID,
    token_hash: bytes,
    expires_at: datetime,
    user_agent: str | None,
) -> uuid.UUID | None:
    token_id: uuid.UUID | None = (
        await session.execute(
            text("SELECT auth_rotate_refresh_token(:old_id, :token_hash, :expires_at, :ua)"),
            {
                "old_id": old_id,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "ua": user_agent,
            },
        )
    ).scalar_one()
    return token_id


async def revoke_refresh_family(session: AsyncSession, family_id: uuid.UUID) -> int:
    revoked: int = (
        await session.execute(
            text("SELECT auth_revoke_refresh_family(:family_id)"), {"family_id": family_id}
        )
    ).scalar_one()
    return revoked


async def set_last_login(session: AsyncSession, user_id: uuid.UUID, at: datetime) -> None:
    # Runs in the user's tenant context; RLS limits it to that organisation.
    await session.execute(
        text("UPDATE users SET last_login_at = :at WHERE id = :user_id"),
        {"at": at, "user_id": user_id},
    )
