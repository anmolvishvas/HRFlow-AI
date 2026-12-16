"""Sign-in sessions: login, refresh and logout (ARCHITECTURE §7.1; API §5.1, §8).

Every failure the caller can see is the same `Unauthenticated`, so responses
never reveal whether an email exists, a password was wrong, a token was reused
or an account is inactive.
"""

import ipaddress
import uuid
from dataclasses import dataclass
from datetime import datetime

import structlog
from redis.asyncio import Redis

from app.core import audit, ratelimit
from app.core.audit import AuditActor, AuditOutcome
from app.core.auth import load_user_state
from app.core.config import Settings
from app.core.db import Database
from app.core.errors import Unauthenticated
from app.core.security import (
    hash_opaque_token,
    issue_access_token,
    new_opaque_token,
    verify_against_dummy,
    verify_password,
)
from app.core.tenancy import TenantContext
from app.modules.auth import repository
from app.modules.auth.repository import LoginCandidate, StoredRefreshToken

_log = structlog.get_logger("auth")


@dataclass(frozen=True, slots=True)
class AuthDeps:
    db: Database
    redis: Redis
    settings: Settings


@dataclass(frozen=True, slots=True)
class ClientInfo:
    ip: str
    user_agent: str | None

    @property
    def audit_ip(self) -> str | None:
        """The IP for audit entries (`inet`), or None if the peer address is not an IP."""
        try:
            return str(ipaddress.ip_address(self.ip))
        except ValueError:
            return None


@dataclass(frozen=True, slots=True)
class IssuedSession:
    access_token: str
    expires_in: int
    refresh_token: str


def _access_token(
    deps: AuthDeps, context: TenantContext, user_id: uuid.UUID, token_version: int, now: datetime
) -> str:
    return issue_access_token(
        secret=deps.settings.jwt_secret.get_secret_value(),
        user_id=user_id,
        organisation_id=context.organisation_id,
        token_version=token_version,
        ttl=deps.settings.access_token_ttl,
        now=now,
    )


async def _audit_failed_login(
    deps: AuthDeps, user: LoginCandidate | None, locked: bool, client: ClientInfo
) -> None:
    # FR-AUTH-10. An unknown email (or a Super Admin) has no organisation to audit
    # under, so only a log line is written, without the email.
    if user is None or user.organisation_id is None:
        _log.info("login_failed", lockout_started=locked)
        return
    actions = ["auth.login", "auth.login.lockout"] if locked else ["auth.login"]
    async with deps.db.transaction(TenantContext(user.organisation_id)) as session:
        for action in actions:
            await audit.record(
                session,
                actor=AuditActor(user_id=None),
                action=action,
                entity_type="user",
                entity_id=user.id,
                outcome=AuditOutcome.FAILED,
                ip_address=client.audit_ip,
                user_agent=client.user_agent,
            )


async def login(
    deps: AuthDeps, *, email: str, password: str, client: ClientInfo, now: datetime
) -> IssuedSession:
    """Check credentials and start a new session (FR-AUTH-01, FR-AUTH-08)."""
    await ratelimit.hit(deps.redis, ratelimit.LOGIN_PER_IP, client.ip)
    await ratelimit.check_login_lock(deps.redis, email)

    async with deps.db.pre_tenant_transaction() as session:
        user = await repository.user_by_email(session, email)
    if user is None or user.password_hash is None:
        # Spend the same hashing time, so timing does not reveal unknown emails.
        verify_against_dummy(password)
        password_ok = False
    else:
        password_ok = verify_password(user.password_hash, password)
    if user is None or not password_ok:
        locked = await ratelimit.record_login_failure(deps.redis, email)
        await _audit_failed_login(deps, user, locked, client)
        raise Unauthenticated

    if user.organisation_id is None:
        # Super Admin sign-in arrives with the platform module.
        raise Unauthenticated
    context = TenantContext(user.organisation_id, user.id)
    state = await load_user_state(deps.db, context)
    if state is None or state.status != "active" or state.organisation_status != "active":
        raise Unauthenticated
    await ratelimit.clear_login_failures(deps.redis, email)

    refresh_token = new_opaque_token()
    async with deps.db.transaction(context) as session:
        await repository.issue_refresh_token(
            session,
            user_id=user.id,
            token_hash=hash_opaque_token(refresh_token),
            expires_at=now + deps.settings.refresh_token_ttl,
            user_agent=client.user_agent,
        )
        await repository.set_last_login(session, user.id, now)
        await audit.record(
            session,
            actor=AuditActor(user_id=user.id, roles=state.roles),
            action="auth.login",
            entity_type="user",
            entity_id=user.id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )
    return IssuedSession(
        access_token=_access_token(deps, context, user.id, state.token_version, now),
        expires_in=int(deps.settings.access_token_ttl.total_seconds()),
        refresh_token=refresh_token,
    )


async def _end_reused_family(
    deps: AuthDeps, token: StoredRefreshToken, context: TenantContext, client: ClientInfo
) -> None:
    # ARCHITECTURE §7.1: presenting a rotated token suggests theft, so the whole
    # login (every token in the family) ends.
    async with deps.db.transaction(context) as session:
        await repository.revoke_refresh_family(session, token.family_id)
        await audit.record(
            session,
            actor=AuditActor(user_id=None),
            action="auth.refresh.reuse_detected",
            entity_type="user",
            entity_id=token.user_id,
            outcome=AuditOutcome.DENIED,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )


async def refresh(
    deps: AuthDeps, *, refresh_token: str, client: ClientInfo, now: datetime
) -> IssuedSession:
    """Rotate a refresh token and issue a new access token (FR-AUTH-02)."""
    async with deps.db.pre_tenant_transaction() as session:
        token = await repository.refresh_token_by_hash(session, hash_opaque_token(refresh_token))
    if token is None or token.organisation_id is None:
        raise Unauthenticated
    await ratelimit.hit(deps.redis, ratelimit.REFRESH_PER_USER, str(token.user_id))
    context = TenantContext(token.organisation_id, token.user_id)

    if token.revoked_at is not None:
        await _end_reused_family(deps, token, context, client)
        raise Unauthenticated
    if token.expires_at <= now:
        raise Unauthenticated
    state = await load_user_state(deps.db, context)
    if state is None or state.status != "active" or state.organisation_status != "active":
        raise Unauthenticated

    new_token = new_opaque_token()
    async with deps.db.transaction(context) as session:
        new_id = await repository.rotate_refresh_token(
            session,
            old_id=token.id,
            token_hash=hash_opaque_token(new_token),
            expires_at=now + deps.settings.refresh_token_ttl,
            user_agent=client.user_agent,
        )
    if new_id is None:
        # Another request rotated this token first: treat it as reuse.
        await _end_reused_family(deps, token, context, client)
        raise Unauthenticated
    return IssuedSession(
        access_token=_access_token(deps, context, token.user_id, state.token_version, now),
        expires_in=int(deps.settings.access_token_ttl.total_seconds()),
        refresh_token=new_token,
    )


async def logout(deps: AuthDeps, *, refresh_token: str | None, client: ClientInfo) -> None:
    """End the session the refresh token belongs to (FR-AUTH-03). Always succeeds."""
    if not refresh_token:
        return
    async with deps.db.pre_tenant_transaction() as session:
        token = await repository.refresh_token_by_hash(session, hash_opaque_token(refresh_token))
    if token is None:
        return
    if token.organisation_id is None:
        # A Super Admin session: revoke it, but there is no organisation to audit under.
        async with deps.db.pre_tenant_transaction() as session:
            await repository.revoke_refresh_family(session, token.family_id)
        return
    async with deps.db.transaction(TenantContext(token.organisation_id)) as session:
        revoked = await repository.revoke_refresh_family(session, token.family_id)
        if revoked:
            await audit.record(
                session,
                actor=AuditActor(user_id=token.user_id),
                action="auth.logout",
                entity_type="user",
                entity_id=token.user_id,
                ip_address=client.audit_ip,
                user_agent=client.user_agent,
            )
