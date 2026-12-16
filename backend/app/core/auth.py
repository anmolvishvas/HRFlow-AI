"""The signed-in caller (ARCHITECTURE §7.2; API §3.2 steps 2, 3 and 5).

`current_user` verifies the bearer token, applies the default per-user rate
limit (API §8), then loads the user's status, token version and roles, and the
organisation's status. These come from a Redis cache (60 s) when present,
otherwise from the database, so a deactivation or role change takes effect
within 60 s (FR-AUTH-09). The cache holds IDs, statuses and
role names only.

Super Admin sessions (tokens without `org`) are rejected until the platform
module provides their lookup.
"""

import json
import uuid
from dataclasses import dataclass
from typing import Annotated, Any

import structlog
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text

from app.core.db import Database
from app.core.errors import Unauthenticated
from app.core.permissions import Role
from app.core.ratelimit import DEFAULT_PER_USER, hit
from app.core.security import decode_access_token
from app.core.tenancy import TenantContext

PRINCIPAL_CACHE_TTL_S = 60

_bearer = HTTPBearer(auto_error=False)
_log = structlog.get_logger("auth")

_LOAD_STATE = text("""
    SELECT u.status, u.token_version, o.status AS organisation_status,
           coalesce(array_agg(r.role) FILTER (WHERE r.role IS NOT NULL), '{}') AS roles
    FROM users u
    JOIN organisations o ON o.id = u.organisation_id
    LEFT JOIN user_roles r ON r.user_id = u.id
    WHERE u.id = :user_id
    GROUP BY u.status, u.token_version, o.status
""")


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated user of a tenant. Roles come from the database, never the token."""

    user_id: uuid.UUID
    organisation_id: uuid.UUID
    roles: frozenset[Role]

    @property
    def tenant_context(self) -> TenantContext:
        return TenantContext(organisation_id=self.organisation_id, user_id=self.user_id)


@dataclass(frozen=True, slots=True)
class UserState:
    status: str
    token_version: int
    organisation_status: str
    roles: tuple[str, ...]

    def allows(self, token_version: int) -> bool:
        """Whether a session with `token_version` may act (API §3.2 step 3)."""
        return (
            self.status == "active"
            and self.organisation_status == "active"
            and self.token_version == token_version
        )


def _cache_key(context: TenantContext) -> str:
    return f"auth:principal:{context.organisation_id}:{context.user_id}"


async def _cached_state(redis: Redis, context: TenantContext) -> UserState | None:
    # API §13: if Redis is unavailable, the permission cache falls back to the database.
    try:
        raw = await redis.get(_cache_key(context))
    except RedisError:
        _log.warning("principal_cache_unavailable")
        return None
    if raw is None:
        return None
    data: dict[str, Any] = json.loads(raw)
    return UserState(
        data["status"], data["token_version"], data["organisation_status"], tuple(data["roles"])
    )


async def _store_state(redis: Redis, context: TenantContext, state: UserState) -> None:
    payload = {
        "status": state.status,
        "token_version": state.token_version,
        "organisation_status": state.organisation_status,
        "roles": list(state.roles),
    }
    try:
        await redis.set(_cache_key(context), json.dumps(payload), ex=PRINCIPAL_CACHE_TTL_S)
    except RedisError:
        _log.warning("principal_cache_unavailable")


async def evict_principal(redis: Redis, context: TenantContext) -> None:
    """Drop the cached state, so a password, role or status change applies at once.

    If Redis is unavailable the entry still expires within 60 s (FR-AUTH-09).
    """
    try:
        await redis.delete(_cache_key(context))
    except RedisError:
        _log.warning("principal_cache_unavailable")


async def load_user_state(db: Database, context: TenantContext) -> UserState | None:
    """The user's status, token version and roles, and the organisation's status.

    Runs inside the given organisation, so RLS hides a user of any other
    organisation and a forged `org` claim finds nothing.
    """
    async with db.transaction(context) as session:
        row = (await session.execute(_LOAD_STATE, {"user_id": context.user_id})).one_or_none()
    if row is None:
        return None
    return UserState(row.status, row.token_version, row.organisation_status, tuple(row.roles))


async def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal:
    """Authenticate the request or raise `Unauthenticated` (401), never saying why."""
    if credentials is None:
        raise Unauthenticated
    settings = request.app.state.settings
    claims = decode_access_token(
        credentials.credentials, secret=settings.jwt_secret.get_secret_value()
    )
    if claims.organisation_id is None:
        raise Unauthenticated

    redis: Redis = request.app.state.redis
    # API §3.2 step 1. Keyed by user, so it runs once the token's signature is verified.
    await hit(redis, DEFAULT_PER_USER, str(claims.user_id))

    context = TenantContext(organisation_id=claims.organisation_id, user_id=claims.user_id)
    state = await _cached_state(redis, context)
    if state is None:
        state = await load_user_state(request.app.state.db, context)
        if state is None:
            raise Unauthenticated
        await _store_state(redis, context, state)

    if not state.allows(claims.token_version):
        raise Unauthenticated

    structlog.contextvars.bind_contextvars(
        user_id=str(claims.user_id), org_id=str(claims.organisation_id)
    )
    return Principal(
        user_id=claims.user_id,
        organisation_id=claims.organisation_id,
        roles=frozenset(Role(role) for role in state.roles),
    )


CurrentUser = Annotated[Principal, Depends(current_user)]
