"""SQL for the auth module's tables (DATABASE §5.1).

`refresh_tokens` and `user_tokens` are reached only through the SECURITY DEFINER functions in
DATABASE §8.5, which also work before a tenant context exists.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import RowMapping, text
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True)
class LoginCandidate:
    id: uuid.UUID
    organisation_id: uuid.UUID | None
    password_hash: str | None


@dataclass(frozen=True, slots=True)
class StoredUserToken:
    organisation_id: uuid.UUID
    user_id: uuid.UUID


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


async def set_platform_admin_password(
    session: AsyncSession, user_id: uuid.UUID, password_hash: str
) -> bool:
    """Set a Super Admin's password, end any forced change and bump the token version."""
    changed: bool = (
        await session.execute(
            text("SELECT auth_set_platform_admin_password(:user_id, :password_hash)"),
            {"user_id": user_id, "password_hash": password_hash},
        )
    ).scalar_one()
    return changed


async def revoke_user_refresh_tokens(session: AsyncSession, user_id: uuid.UUID) -> int:
    revoked: int = (
        await session.execute(
            text("SELECT auth_revoke_user_refresh_tokens(:user_id)"), {"user_id": user_id}
        )
    ).scalar_one()
    return revoked


async def user_token(
    session: AsyncSession, token_hash: bytes, purpose: str
) -> StoredUserToken | None:
    """An unused, unexpired invite or reset token, without using it."""
    row = (
        await session.execute(
            text("SELECT organisation_id, user_id FROM auth_user_token(:token_hash, :purpose)"),
            {"token_hash": token_hash, "purpose": purpose},
        )
    ).one_or_none()
    return StoredUserToken(row.organisation_id, row.user_id) if row else None


async def issue_user_token(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    purpose: str,
    token_hash: bytes,
    expires_at: datetime,
    created_by: uuid.UUID | None,
) -> uuid.UUID | None:
    """Store a new token; the user's earlier unused tokens for `purpose` stop working."""
    token_id: uuid.UUID | None = (
        await session.execute(
            text("""
                SELECT auth_issue_user_token(
                    :user_id, :purpose, :token_hash, :expires_at, :created_by
                )
            """),
            {
                "user_id": user_id,
                "purpose": purpose,
                "token_hash": token_hash,
                "expires_at": expires_at,
                "created_by": created_by,
            },
        )
    ).scalar_one()
    return token_id


async def consume_user_token(session: AsyncSession, token_hash: bytes, purpose: str) -> bool:
    """Mark the token used; False if it was already used, expired or never existed."""
    row = (
        await session.execute(
            text("SELECT id FROM auth_consume_user_token(:token_hash, :purpose)"),
            {"token_hash": token_hash, "purpose": purpose},
        )
    ).one_or_none()
    return row is not None


# The statements below run in the user's tenant context; RLS limits them to it.


async def email_of(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    email: str | None = (
        await session.execute(text("SELECT email FROM users WHERE id = :id"), {"id": user_id})
    ).scalar_one_or_none()
    return email


async def password_hash_of(session: AsyncSession, user_id: uuid.UUID) -> str | None:
    password_hash: str | None = (
        await session.execute(
            text("SELECT password_hash FROM users WHERE id = :id"), {"id": user_id}
        )
    ).scalar_one_or_none()
    return password_hash


async def set_password(session: AsyncSession, user_id: uuid.UUID, password_hash: str) -> bool:
    """Replace an active user's password and end their sessions by bumping
    `token_version`. False if the user is not active."""
    row = (
        await session.execute(
            text("""
                UPDATE users SET password_hash = :hash, token_version = token_version + 1
                WHERE id = :id AND status = 'active'
                RETURNING id
            """),
            {"hash": password_hash, "id": user_id},
        )
    ).one_or_none()
    return row is not None


@dataclass(frozen=True, slots=True)
class InviteTarget:
    email: str
    status: str
    organisation_name: str
    organisation_status: str


async def insert_invited_user(
    session: AsyncSession, organisation_id: uuid.UUID, email: str
) -> uuid.UUID | None:
    """Add an `invited` user; None if the email is already taken (emails are global, DB-01)."""
    user_id: uuid.UUID | None = (
        await session.execute(
            text("""
                INSERT INTO users (organisation_id, email, status)
                VALUES (:organisation_id, :email, 'invited')
                ON CONFLICT (email) DO NOTHING
                RETURNING id
            """),
            {"organisation_id": organisation_id, "email": email},
        )
    ).scalar_one_or_none()
    return user_id


async def grant_roles(
    session: AsyncSession,
    *,
    organisation_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    granted_by: uuid.UUID | None,
) -> None:
    await session.execute(
        text("""
            INSERT INTO user_roles (organisation_id, user_id, role, granted_by)
            SELECT :organisation_id, :user_id, role, :granted_by
            FROM unnest(CAST(:roles AS text[])) AS role
        """),
        {
            "organisation_id": organisation_id,
            "user_id": user_id,
            "roles": roles,
            "granted_by": granted_by,
        },
    )


async def invite_target(session: AsyncSession, user_id: uuid.UUID) -> InviteTarget | None:
    row = (
        await session.execute(
            text("""
                SELECT u.email, u.status, o.name AS organisation_name,
                       o.status AS organisation_status
                FROM users u JOIN organisations o ON o.id = u.organisation_id
                WHERE u.id = :id
            """),
            {"id": user_id},
        )
    ).one_or_none()
    if row is None:
        return None
    return InviteTarget(row.email, row.status, row.organisation_name, row.organisation_status)


async def activate_invited_user(
    session: AsyncSession, user_id: uuid.UUID, password_hash: str
) -> bool:
    """Set the first password and activate; False unless the user is still `invited`."""
    row = (
        await session.execute(
            text("""
                UPDATE users SET password_hash = :hash, status = 'active'
                WHERE id = :id AND status = 'invited'
                RETURNING id
            """),
            {"hash": password_hash, "id": user_id},
        )
    ).one_or_none()
    return row is not None


@dataclass(frozen=True, slots=True)
class MeRow:
    email: str
    status: str
    organisation_id: uuid.UUID
    organisation_name: str


async def me(session: AsyncSession, user_id: uuid.UUID) -> MeRow | None:
    row = (
        await session.execute(
            text("""
                SELECT u.email, u.status, o.id AS organisation_id, o.name AS organisation_name
                FROM users u JOIN organisations o ON o.id = u.organisation_id
                WHERE u.id = :id
            """),
            {"id": user_id},
        )
    ).one_or_none()
    if row is None:
        return None
    return MeRow(row.email, row.status, row.organisation_id, row.organisation_name)


async def acknowledged_at(
    session: AsyncSession, user_id: uuid.UUID, notice_version: str
) -> datetime | None:
    at: datetime | None = (
        await session.execute(
            text("""
                SELECT acknowledged_at FROM privacy_acknowledgements
                WHERE user_id = :user_id AND notice_version = :version
            """),
            {"user_id": user_id, "version": notice_version},
        )
    ).scalar_one_or_none()
    return at


async def acknowledge(
    session: AsyncSession, organisation_id: uuid.UUID, user_id: uuid.UUID, notice_version: str
) -> None:
    """Record consent. Append-only (DB-10): acknowledging again changes nothing."""
    await session.execute(
        text("""
            INSERT INTO privacy_acknowledgements (organisation_id, user_id, notice_version)
            VALUES (:organisation_id, :user_id, :version)
            ON CONFLICT (user_id, notice_version) DO NOTHING
        """),
        {"organisation_id": organisation_id, "user_id": user_id, "version": notice_version},
    )


# --- Users and roles ------------------------------------------------------------------

_USER_COLUMNS = """
    u.id, u.email, u.status, u.last_login_at, u.created_at, u.token_version,
    u.password_hash IS NOT NULL AS has_password,
    coalesce(
        (SELECT array_agg(r.role ORDER BY r.role) FROM user_roles r WHERE r.user_id = u.id),
        '{}'
    ) AS roles
"""
# Whitelisted sort expressions (API §2.6); the id keeps pages stable.
USER_SORTS = {
    "created_at": "u.created_at, u.id",
    "-created_at": "u.created_at DESC, u.id DESC",
    "email": "u.email, u.id",
    "-email": "u.email DESC, u.id DESC",
}


@dataclass(frozen=True, slots=True)
class UserRow:
    id: uuid.UUID
    email: str
    status: str
    last_login_at: datetime | None
    created_at: datetime
    token_version: int
    has_password: bool
    roles: tuple[str, ...]


def _user_row(row: RowMapping) -> UserRow:
    return UserRow(
        id=row["id"],
        email=row["email"],
        status=row["status"],
        last_login_at=row["last_login_at"],
        created_at=row["created_at"],
        token_version=row["token_version"],
        has_password=row["has_password"],
        roles=tuple(row["roles"]),
    )


async def list_users(
    session: AsyncSession, *, statuses: list[str], sort: str, limit: int, offset: int
) -> tuple[list[UserRow], int]:
    """A page of the organisation's users (RLS limits it to the context) and the total."""
    order_by = USER_SORTS[sort]
    where = "WHERE u.status = ANY(CAST(:statuses AS text[]))" if statuses else ""
    rows = (
        (
            await session.execute(
                # Only whitelisted fragments are formatted in; values are bound.
                text(f"""
                SELECT {_USER_COLUMNS}, count(*) OVER () AS total
                FROM users u {where}
                ORDER BY {order_by} LIMIT :limit OFFSET :offset
            """),  # noqa: S608 - fragments come from USER_SORTS and constants only
                {"statuses": statuses, "limit": limit, "offset": offset},
            )
        )
        .mappings()
        .all()
    )
    if rows:
        return [_user_row(row) for row in rows], int(rows[0]["total"])
    total: int = (
        await session.execute(
            text(f"SELECT count(*) FROM users u {where}"),  # noqa: S608 - constant fragment
            {"statuses": statuses},
        )
    ).scalar_one()
    return [], total


async def user(session: AsyncSession, user_id: uuid.UUID) -> UserRow | None:
    row = (
        (
            await session.execute(
                text(f"SELECT {_USER_COLUMNS} FROM users u WHERE u.id = :id"),  # noqa: S608 - constant
                {"id": user_id},
            )
        )
        .mappings()
        .one_or_none()
    )
    return _user_row(row) if row else None


async def bump_version(session: AsyncSession, user_id: uuid.UUID, expected: int) -> bool:
    """Increment `token_version` if it is still `expected`; ends the user's access tokens."""
    row = (
        await session.execute(
            text("""
                UPDATE users SET token_version = token_version + 1
                WHERE id = :id AND token_version = :expected
                RETURNING id
            """),
            {"id": user_id, "expected": expected},
        )
    ).one_or_none()
    return row is not None


async def replace_roles(
    session: AsyncSession,
    *,
    organisation_id: uuid.UUID,
    user_id: uuid.UUID,
    roles: list[str],
    granted_by: uuid.UUID,
) -> None:
    await session.execute(text("DELETE FROM user_roles WHERE user_id = :id"), {"id": user_id})
    await grant_roles(
        session,
        organisation_id=organisation_id,
        user_id=user_id,
        roles=roles,
        granted_by=granted_by,
    )


async def set_status(session: AsyncSession, user_id: uuid.UUID, status: str) -> None:
    await session.execute(
        text("UPDATE users SET status = :status WHERE id = :id"),
        {"status": status, "id": user_id},
    )
