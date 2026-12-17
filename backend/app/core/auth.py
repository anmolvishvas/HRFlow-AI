"""The signed-in caller (ARCHITECTURE §7.2; API §3.2 steps 2, 3 and 5).

`current_user` verifies the bearer token, applies the default per-user rate
limit (API §8), then loads the user's status, token version and roles, and the
organisation's status. These come from a Redis cache (60 s) when present,
otherwise from the database, so a deactivation or role change takes effect
within 60 s (FR-AUTH-09). The cache holds IDs, statuses and
role names only.

Routes depend on `CurrentUser`, which also requires the current privacy notice
to be acknowledged (API §3.2 step 4; FR-CMP-01). Only `/auth/*`, `/me` and
`/privacy-notice/*` use `SignedInUser`, which skips that check, so a new route
cannot forget it.

Super Admin sessions (tokens without `org`) are checked through a SECURITY
DEFINER lookup on every request, without the cache (DB-14). A Super Admin gets
404 from tenant routes (API §3.2); only routes that accept `SignedInAccount`
(`/me`, `/auth/password/change`) serve both kinds of caller. Super Admins have
no privacy gate: they hold no tenant data (API-17).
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
from app.core.errors import NotFound, PasswordChangeRequired, PrivacyAckRequired, Unauthenticated
from app.core.permissions import Role
from app.core.ratelimit import DEFAULT_PER_USER, hit
from app.core.security import decode_access_token
from app.core.tenancy import TenantContext

PRINCIPAL_CACHE_TTL_S = 60

# FR-CMP-01. The notice text is `app/core/data/privacy_notice.md` (API-15). Changing
# the text means a new version, which every user acknowledges again.
PRIVACY_NOTICE_VERSION = "2026-12-v1"

_bearer = HTTPBearer(auto_error=False)
_log = structlog.get_logger("auth")

_LOAD_STATE = text("""
    SELECT u.status, u.token_version, o.status AS organisation_status,
           coalesce(array_agg(r.role) FILTER (WHERE r.role IS NOT NULL), '{}') AS roles,
           EXISTS (
               SELECT 1 FROM privacy_acknowledgements p
               WHERE p.user_id = u.id AND p.notice_version = :notice_version
           ) AS privacy_acknowledged
    FROM users u
    JOIN organisations o ON o.id = u.organisation_id
    LEFT JOIN user_roles r ON r.user_id = u.id
    WHERE u.id = :user_id
    GROUP BY u.id, u.status, u.token_version, o.status
""")
_LOAD_PLATFORM_ADMIN = text(
    "SELECT email, status, token_version, password_change_required "
    "FROM auth_platform_admin(:user_id)"
)


@dataclass(frozen=True, slots=True)
class Principal:
    """The authenticated user of a tenant. Roles come from the database, never the token."""

    user_id: uuid.UUID
    organisation_id: uuid.UUID
    roles: frozenset[Role]
    privacy_acknowledged: bool

    @property
    def tenant_context(self) -> TenantContext:
        return TenantContext(organisation_id=self.organisation_id, user_id=self.user_id)


@dataclass(frozen=True, slots=True)
class UserState:
    status: str
    token_version: int
    organisation_status: str
    roles: tuple[str, ...]
    privacy_acknowledged: bool

    def allows(self, token_version: int) -> bool:
        """Whether a session with `token_version` may act (API §3.2 step 3)."""
        return (
            self.status == "active"
            and self.organisation_status == "active"
            and self.token_version == token_version
        )


@dataclass(frozen=True, slots=True)
class PlatformPrincipal:
    """A Super Admin: no organisation, and only the `platform` permissions (API §3.3)."""

    user_id: uuid.UUID
    # DB-14: the bootstrap password must be changed before platform routes open.
    password_change_required: bool

    @property
    def roles(self) -> frozenset[Role]:
        return frozenset({Role.SUPER_ADMIN})


@dataclass(frozen=True, slots=True)
class PlatformAdminState:
    email: str
    status: str
    token_version: int
    password_change_required: bool

    def allows(self, token_version: int) -> bool:
        return self.status == "active" and self.token_version == token_version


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
    if "privacy_acknowledged" not in data:
        return None  # written before this field existed
    return UserState(
        data["status"],
        data["token_version"],
        data["organisation_status"],
        tuple(data["roles"]),
        bool(data["privacy_acknowledged"]),
    )


async def _store_state(redis: Redis, context: TenantContext, state: UserState) -> None:
    payload = {
        "status": state.status,
        "token_version": state.token_version,
        "organisation_status": state.organisation_status,
        "roles": list(state.roles),
        "privacy_acknowledged": state.privacy_acknowledged,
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


async def evict_organisation_principals(redis: Redis, organisation_id: uuid.UUID) -> None:
    """Drop every cached state of one organisation, so a suspension applies at once.

    If Redis is unavailable the entries still expire within 60 s (FR-AUTH-09).
    """
    try:
        keys = [key async for key in redis.scan_iter(match=f"auth:principal:{organisation_id}:*")]
        if keys:
            await redis.delete(*keys)
    except RedisError:
        _log.warning("principal_cache_unavailable")


async def load_user_state(db: Database, context: TenantContext) -> UserState | None:
    """The user's status, token version and roles, and the organisation's status.

    Runs inside the given organisation, so RLS hides a user of any other
    organisation and a forged `org` claim finds nothing.
    """
    async with db.transaction(context) as session:
        row = (
            await session.execute(
                _LOAD_STATE,
                {"user_id": context.user_id, "notice_version": PRIVACY_NOTICE_VERSION},
            )
        ).one_or_none()
    if row is None:
        return None
    return UserState(
        row.status,
        row.token_version,
        row.organisation_status,
        tuple(row.roles),
        row.privacy_acknowledged,
    )


async def load_platform_admin_state(db: Database, user_id: uuid.UUID) -> PlatformAdminState | None:
    """A Super Admin's state, or None if `user_id` is not a Super Admin (DB-14)."""
    async with db.pre_tenant_transaction() as session:
        row = (await session.execute(_LOAD_PLATFORM_ADMIN, {"user_id": user_id})).one_or_none()
    if row is None:
        return None
    return PlatformAdminState(
        str(row.email), row.status, row.token_version, row.password_change_required
    )


async def signed_in_account(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> Principal | PlatformPrincipal:
    """Authenticate the request or raise `Unauthenticated` (401), never saying why."""
    if credentials is None:
        raise Unauthenticated
    settings = request.app.state.settings
    claims = decode_access_token(
        credentials.credentials, secret=settings.jwt_secret.get_secret_value()
    )

    redis: Redis = request.app.state.redis
    # API §3.2 step 1. Keyed by user, so it runs once the token's signature is verified.
    await hit(redis, DEFAULT_PER_USER, str(claims.user_id))

    if claims.organisation_id is None:
        admin = await load_platform_admin_state(request.app.state.db, claims.user_id)
        if admin is None or not admin.allows(claims.token_version):
            raise Unauthenticated
        structlog.contextvars.bind_contextvars(user_id=str(claims.user_id))
        return PlatformPrincipal(claims.user_id, admin.password_change_required)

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
        privacy_acknowledged=state.privacy_acknowledged,
    )


async def current_user(
    account: Annotated[Principal | PlatformPrincipal, Depends(signed_in_account)],
) -> Principal:
    """A tenant user. A Super Admin gets 404 here, as on every tenant route (API §3.2)."""
    if isinstance(account, PlatformPrincipal):
        raise NotFound
    return account


async def platform_admin(
    account: Annotated[Principal | PlatformPrincipal, Depends(signed_in_account)],
) -> PlatformPrincipal:
    """A Super Admin. Tenant users get 404 here (API §3.2); a Super Admin who has not yet
    replaced the bootstrap password gets 403 `password-change-required` (DB-14)."""
    if isinstance(account, Principal):
        raise NotFound
    if account.password_change_required:
        raise PasswordChangeRequired
    return account


async def acknowledged_user(principal: Annotated[Principal, Depends(current_user)]) -> Principal:
    """`current_user`, but 403 `privacy-ack-required` until the notice is acknowledged."""
    if not principal.privacy_acknowledged:
        raise PrivacyAckRequired
    return principal


# Every route except /auth/*, /me and /privacy-notice/* (API §3.2 step 4).
CurrentUser = Annotated[Principal, Depends(acknowledged_user)]
# Only for the routes a user needs before acknowledging the notice.
SignedInUser = Annotated[Principal, Depends(current_user)]
# Only for the routes that serve Super Admins too: /me and /auth/password/change.
SignedInAccount = Annotated[Principal | PlatformPrincipal, Depends(signed_in_account)]
# Every /platform/* route.
PlatformAdmin = Annotated[PlatformPrincipal, Depends(platform_admin)]
