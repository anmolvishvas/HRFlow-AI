"""Sign-in sessions and passwords (ARCHITECTURE §7.1; API §5.1, §8).

Login, refresh and logout: every failure the caller can see is the same
`Unauthenticated`, so responses never reveal whether an email exists, a password
was wrong, a token was reused or an account is inactive.

Password recovery: a forgot request gets the same answer whether or not the
email has an account (FR-AUTH-05). Reset and change end every session.

Invites: an Org Admin invites a user, who sets their first password from a
single-use, expiring link (FR-AUTH-04).

The signed-in user: `/me` and the privacy notice (FR-CMP-01), both available
before the notice is acknowledged.

Users and roles: Org Admins change roles and deactivate users; both end the
user's access at once (FR-AUTH-09). An Org Admin cannot remove their own Org
Admin role or deactivate themselves, so every organisation keeps one (API-16).

Super Admins (no organisation) sign in, refresh, log out and change their
password through the same routes. Their rows are reached through SECURITY
DEFINER functions, and their events are audited with no organisation, through
the platform database (DB-14).
"""

import ipaddress
import uuid
from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from importlib import resources

import structlog
from redis.asyncio import Redis
from saq import Queue
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import audit, email, ratelimit
from app.core.audit import AuditActor, AuditOutcome
from app.core.auth import (
    PRIVACY_NOTICE_VERSION,
    PlatformPrincipal,
    Principal,
    evict_principal,
    load_platform_admin_state,
    load_user_state,
)
from app.core.config import Settings
from app.core.db import Database, PlatformDatabase
from app.core.email import EmailTemplate, RenderedEmail
from app.core.errors import Conflict, FieldError, NotFound, Unauthenticated, ValidationError
from app.core.permissions import (
    AUTH_INVITE_RESEND,
    AUTH_USER_MANAGE,
    AUTH_USER_READ,
    Role,
    Scope,
    effective_permissions,
    require,
)
from app.core.routing import Page
from app.core.security import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    PasswordIssue,
    hash_opaque_token,
    hash_password,
    issue_access_token,
    new_opaque_token,
    password_issue,
    verify_against_dummy,
    verify_password,
)
from app.core.tenancy import TenantContext
from app.modules.auth import repository
from app.modules.auth.repository import (
    InviteTarget,
    LoginCandidate,
    StoredRefreshToken,
    UserRow,
)
from app.modules.auth.schemas import (
    AcknowledgeNoticeRequest,
    InviteDetails,
    InvitedUser,
    InviteEmail,
    InviteUserRequest,
    MeResponse,
    OrganisationSummary,
    PasswordResetEmail,
    PrivacyNotice,
    PrivacyStatus,
    ReplaceRolesRequest,
    UserSort,
    UserStatus,
    UserSummary,
)

_log = structlog.get_logger("auth")


@dataclass(frozen=True, slots=True)
class AuthDeps:
    db: Database
    platform_db: PlatformDatabase
    redis: Redis
    settings: Settings
    queue: Queue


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
    deps: AuthDeps,
    organisation_id: uuid.UUID | None,
    user_id: uuid.UUID,
    token_version: int,
    now: datetime,
) -> str:
    return issue_access_token(
        secret=deps.settings.jwt_secret.get_secret_value(),
        user_id=user_id,
        organisation_id=organisation_id,
        token_version=token_version,
        ttl=deps.settings.access_token_ttl,
        now=now,
    )


SUPER_ADMIN_ROLES = (Role.SUPER_ADMIN.value,)


def _audit_transaction(
    deps: AuthDeps, organisation_id: uuid.UUID | None
) -> AbstractAsyncContextManager[AsyncSession]:
    """A transaction to audit in: the organisation's, or the platform's for a Super
    Admin, whose events have no organisation (DB-14)."""
    if organisation_id is None:
        return deps.platform_db.transaction()
    return deps.db.transaction(TenantContext(organisation_id))


async def _audit_failed_login(
    deps: AuthDeps, user: LoginCandidate | None, locked: bool, client: ClientInfo
) -> None:
    # FR-AUTH-10. An unknown email has no organisation to audit under, so only a log
    # line is written, without the email.
    if user is None:
        _log.info("login_failed", lockout_started=locked)
        return
    actions = ["auth.login", "auth.login.lockout"] if locked else ["auth.login"]
    async with _audit_transaction(deps, user.organisation_id) as session:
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
        return await _platform_admin_login(deps, user, email=email, client=client, now=now)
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
        access_token=_access_token(deps, user.organisation_id, user.id, state.token_version, now),
        expires_in=int(deps.settings.access_token_ttl.total_seconds()),
        refresh_token=refresh_token,
    )


async def _platform_admin_login(
    deps: AuthDeps, user: LoginCandidate, *, email: str, client: ClientInfo, now: datetime
) -> IssuedSession:
    """Start a Super Admin session: no organisation in the token (ARCHITECTURE §7.1)."""
    admin = await load_platform_admin_state(deps.db, user.id)
    if admin is None or admin.status != "active":
        raise Unauthenticated
    await ratelimit.clear_login_failures(deps.redis, email)

    refresh_token = new_opaque_token()
    async with deps.db.pre_tenant_transaction() as session:
        await repository.issue_refresh_token(
            session,
            user_id=user.id,
            token_hash=hash_opaque_token(refresh_token),
            expires_at=now + deps.settings.refresh_token_ttl,
            user_agent=client.user_agent,
        )
    async with deps.platform_db.transaction() as session:
        await audit.record(
            session,
            actor=AuditActor(user_id=user.id, roles=SUPER_ADMIN_ROLES),
            action="auth.login",
            entity_type="user",
            entity_id=user.id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )
    return IssuedSession(
        access_token=_access_token(deps, None, user.id, admin.token_version, now),
        expires_in=int(deps.settings.access_token_ttl.total_seconds()),
        refresh_token=refresh_token,
    )


async def _end_reused_family(deps: AuthDeps, token: StoredRefreshToken, client: ClientInfo) -> None:
    # ARCHITECTURE §7.1: presenting a rotated token suggests theft, so the whole
    # login (every token in the family) ends.
    if token.organisation_id is None:
        async with deps.db.pre_tenant_transaction() as session:
            await repository.revoke_refresh_family(session, token.family_id)
    async with _audit_transaction(deps, token.organisation_id) as session:
        if token.organisation_id is not None:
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


async def _active_token_version(deps: AuthDeps, token: StoredRefreshToken) -> int | None:
    """The token version of the session's user, or None if they may not continue."""
    if token.organisation_id is None:
        admin = await load_platform_admin_state(deps.db, token.user_id)
        return admin.token_version if admin is not None and admin.status == "active" else None
    state = await load_user_state(deps.db, TenantContext(token.organisation_id, token.user_id))
    if state is None or state.status != "active" or state.organisation_status != "active":
        return None
    return state.token_version


def _session_transaction(
    deps: AuthDeps, token: StoredRefreshToken
) -> AbstractAsyncContextManager[AsyncSession]:
    if token.organisation_id is None:
        return deps.db.pre_tenant_transaction()
    return deps.db.transaction(TenantContext(token.organisation_id, token.user_id))


async def refresh(
    deps: AuthDeps, *, refresh_token: str, client: ClientInfo, now: datetime
) -> IssuedSession:
    """Rotate a refresh token and issue a new access token (FR-AUTH-02)."""
    async with deps.db.pre_tenant_transaction() as session:
        token = await repository.refresh_token_by_hash(session, hash_opaque_token(refresh_token))
    if token is None:
        raise Unauthenticated
    await ratelimit.hit(deps.redis, ratelimit.REFRESH_PER_USER, str(token.user_id))

    if token.revoked_at is not None:
        await _end_reused_family(deps, token, client)
        raise Unauthenticated
    if token.expires_at <= now:
        raise Unauthenticated
    token_version = await _active_token_version(deps, token)
    if token_version is None:
        raise Unauthenticated

    new_token = new_opaque_token()
    async with _session_transaction(deps, token) as session:
        new_id = await repository.rotate_refresh_token(
            session,
            old_id=token.id,
            token_hash=hash_opaque_token(new_token),
            expires_at=now + deps.settings.refresh_token_ttl,
            user_agent=client.user_agent,
        )
    if new_id is None:
        # Another request rotated this token first: treat it as reuse.
        await _end_reused_family(deps, token, client)
        raise Unauthenticated
    return IssuedSession(
        access_token=_access_token(deps, token.organisation_id, token.user_id, token_version, now),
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
        async with deps.db.pre_tenant_transaction() as session:
            revoked = await repository.revoke_refresh_family(session, token.family_id)
    async with _audit_transaction(deps, token.organisation_id) as session:
        if token.organisation_id is not None:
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


# --- Passwords ------------------------------------------------------------------------

RESET_PURPOSE = "password_reset"

_POLICY_MESSAGES = {
    PasswordIssue.TOO_SHORT: f"Use at least {MIN_PASSWORD_LENGTH} characters.",
    PasswordIssue.TOO_LONG: f"Use at most {MAX_PASSWORD_LENGTH} characters.",
    PasswordIssue.TOO_COMMON: "This password is too common. Choose another one.",
}
INVALID_LINK = FieldError(
    "token", "invalid_or_expired", "This link is invalid or has expired. Ask for a new one."
)
WRONG_PASSWORD = FieldError("current_password", "incorrect", "Your current password is incorrect.")


def _check_new_password(password: str, field: str = "new_password") -> None:
    issue = password_issue(password)
    if issue is not None:
        raise ValidationError(FieldError(field, issue.value, _POLICY_MESSAGES[issue]))


def _link(settings: Settings, page: str, token: str) -> str:
    # API-13: the token travels in the fragment, which browsers never send to a
    # server, so it stays out of proxy logs and Referer headers.
    return f"{str(settings.app_base_url).rstrip('/')}/{page}#token={token}"


def reset_url(settings: Settings, token: str) -> str:
    return _link(settings, "reset-password", token)


def render_password_reset(params: dict[str, object]) -> RenderedEmail:
    """The `password_reset` email (FR-AUTH-05). Raises ValueError for bad params."""
    data = PasswordResetEmail.model_validate(params)
    return RenderedEmail(
        subject="Reset your HRFlow AI password",
        text=(
            "We received a request to reset your HRFlow AI password.\n\n"
            f"Set a new password here:\n{data.reset_url}\n\n"
            f"The link works once and expires in {data.expires_in_minutes} minutes.\n\n"
            "If you did not ask for this, ignore this email; your password stays the same."
        ),
    )


async def forgot_password(
    deps: AuthDeps, *, email_address: str, client: ClientInfo, now: datetime
) -> None:
    """Email a reset link if the address belongs to an active user (FR-AUTH-05).

    The caller always gets the same answer. Super Admins recover through the
    platform module.
    """
    await ratelimit.hit(deps.redis, ratelimit.RECOVERY_PER_IP, client.ip)
    await ratelimit.hit(deps.redis, ratelimit.RECOVERY_PER_EMAIL, email_address)

    async with deps.db.pre_tenant_transaction() as session:
        user = await repository.user_by_email(session, email_address)
    if user is None or user.organisation_id is None:
        return
    context = TenantContext(user.organisation_id, user.id)
    state = await load_user_state(deps.db, context)
    if state is None or state.status != "active" or state.organisation_status != "active":
        return

    token = new_opaque_token()
    ttl = deps.settings.reset_token_ttl
    async with deps.db.transaction(context) as session:
        # The stored address, not the typed one: the lookup ignores case.
        to_email = await repository.email_of(session, user.id)
        if to_email is None:
            return
        await repository.issue_user_token(
            session,
            user_id=user.id,
            purpose=RESET_PURPOSE,
            token_hash=hash_opaque_token(token),
            expires_at=now + ttl,
            created_by=None,
        )
        await email.queue_email(
            session,
            context,
            to_email=to_email,
            template=EmailTemplate.PASSWORD_RESET,
            params=PasswordResetEmail(
                reset_url=reset_url(deps.settings, token),
                expires_in_minutes=int(ttl.total_seconds() // 60),
            ),
        )
        await audit.record(
            session,
            actor=AuditActor(user_id=None),
            action="auth.password.reset_requested",
            entity_type="user",
            entity_id=user.id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )
    await email.nudge_sender(deps.queue)


async def reset_password(
    deps: AuthDeps, *, token: str, new_password: str, client: ClientInfo
) -> None:
    """Set a new password with a reset link; every session ends (FR-AUTH-05)."""
    await ratelimit.hit(deps.redis, ratelimit.RECOVERY_PER_IP, client.ip)
    _check_new_password(new_password)
    token_hash = hash_opaque_token(token)
    async with deps.db.pre_tenant_transaction() as session:
        found = await repository.user_token(session, token_hash, RESET_PURPOSE)
    if found is None:
        raise ValidationError(INVALID_LINK)

    context = TenantContext(found.organisation_id, found.user_id)
    password_hash = hash_password(new_password)
    async with deps.db.transaction(context) as session:
        # Used and changed in one transaction: a concurrent reset with the same
        # link finds it used, and a failure leaves the link usable.
        if not await repository.consume_user_token(session, token_hash, RESET_PURPOSE):
            raise ValidationError(INVALID_LINK)
        if not await repository.set_password(session, found.user_id, password_hash):
            raise ValidationError(INVALID_LINK)
        await repository.revoke_user_refresh_tokens(session, found.user_id)
        await audit.record(
            session,
            actor=AuditActor(user_id=found.user_id),
            action="auth.password.reset",
            entity_type="user",
            entity_id=found.user_id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )
    await evict_principal(deps.redis, context)


async def change_password(
    deps: AuthDeps,
    principal: Principal | PlatformPrincipal,
    *,
    current_password: str,
    new_password: str,
    client: ClientInfo,
) -> None:
    """Change the caller's password; every session ends, this one included."""
    _check_new_password(new_password)
    if isinstance(principal, PlatformPrincipal):
        await _change_platform_admin_password(
            deps,
            principal,
            current_password=current_password,
            new_password=new_password,
            client=client,
        )
        return
    context = principal.tenant_context
    actor = AuditActor(user_id=principal.user_id, roles=tuple(sorted(principal.roles)))
    async with deps.db.transaction(context) as session:
        stored = await repository.password_hash_of(session, principal.user_id)
    if stored is None or not verify_password(stored, current_password):
        async with deps.db.transaction(context) as session:
            await audit.record(
                session,
                actor=actor,
                action="auth.password.change",
                entity_type="user",
                entity_id=principal.user_id,
                outcome=AuditOutcome.FAILED,
                ip_address=client.audit_ip,
                user_agent=client.user_agent,
            )
        raise ValidationError(WRONG_PASSWORD)

    password_hash = hash_password(new_password)
    async with deps.db.transaction(context) as session:
        if not await repository.set_password(session, principal.user_id, password_hash):
            raise Unauthenticated
        await repository.revoke_user_refresh_tokens(session, principal.user_id)
        await audit.record(
            session,
            actor=actor,
            action="auth.password.change",
            entity_type="user",
            entity_id=principal.user_id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )
    await evict_principal(deps.redis, context)


SAME_PASSWORD = FieldError(
    "new_password", "same_as_current", "Choose a password different from the current one."
)


async def _change_platform_admin_password(
    deps: AuthDeps,
    principal: PlatformPrincipal,
    *,
    current_password: str,
    new_password: str,
    client: ClientInfo,
) -> None:
    """A Super Admin's change, which also ends the forced change of the bootstrap
    password, so the new password must differ from it (DB-14)."""
    admin = await load_platform_admin_state(deps.db, principal.user_id)
    if admin is None:
        raise Unauthenticated
    async with deps.db.pre_tenant_transaction() as session:
        candidate = await repository.user_by_email(session, admin.email)
    stored = candidate.password_hash if candidate is not None else None
    actor = AuditActor(user_id=principal.user_id, roles=SUPER_ADMIN_ROLES)
    if stored is None or not verify_password(stored, current_password):
        async with deps.platform_db.transaction() as session:
            await audit.record(
                session,
                actor=actor,
                action="auth.password.change",
                entity_type="user",
                entity_id=principal.user_id,
                outcome=AuditOutcome.FAILED,
                ip_address=client.audit_ip,
                user_agent=client.user_agent,
            )
        raise ValidationError(WRONG_PASSWORD)
    if new_password == current_password:
        raise ValidationError(SAME_PASSWORD)

    password_hash = hash_password(new_password)
    async with deps.db.pre_tenant_transaction() as session:
        if not await repository.set_platform_admin_password(
            session, principal.user_id, password_hash
        ):
            raise Unauthenticated
        await repository.revoke_user_refresh_tokens(session, principal.user_id)
    async with deps.platform_db.transaction() as session:
        await audit.record(
            session,
            actor=actor,
            action="auth.password.change",
            entity_type="user",
            entity_id=principal.user_id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )


# --- Invites --------------------------------------------------------------------------

INVITE_PURPOSE = "invite"
EMAIL_TAKEN = "This email address cannot be invited."
NOT_INVITED = "This user has already accepted their invite."


def invite_url(settings: Settings, token: str) -> str:
    return _link(settings, "accept-invite", token)


def render_invite(params: dict[str, object]) -> RenderedEmail:
    """The `invite` email (FR-AUTH-04). Raises ValueError for bad params."""
    data = InviteEmail.model_validate(params)
    return RenderedEmail(
        subject=f"You're invited to {data.organisation_name} on HRFlow AI",
        text=(
            f"You have been invited to join {data.organisation_name} on HRFlow AI.\n\n"
            f"Set your password here:\n{data.invite_url}\n\n"
            f"The link works once and expires in {data.expires_in_hours} hours. "
            "If it has expired, ask your administrator to send a new one.\n\n"
            "If you were not expecting this, you can ignore this email."
        ),
    )


async def _send_invite(
    deps: AuthDeps,
    session: AsyncSession,
    context: TenantContext,
    *,
    user_id: uuid.UUID,
    invited_by: uuid.UUID | None,
    now: datetime,
) -> None:
    """Issue a fresh invite token (older ones stop working) and queue its email."""
    target = await repository.invite_target(session, user_id)
    if target is None:
        raise NotFound
    token = new_opaque_token()
    ttl = deps.settings.invite_token_ttl
    await repository.issue_user_token(
        session,
        user_id=user_id,
        purpose=INVITE_PURPOSE,
        token_hash=hash_opaque_token(token),
        expires_at=now + ttl,
        created_by=invited_by,
    )
    await email.queue_email(
        session,
        context,
        to_email=target.email,
        template=EmailTemplate.INVITE,
        params=InviteEmail(
            organisation_name=target.organisation_name,
            invite_url=invite_url(deps.settings, token),
            expires_in_hours=int(ttl.total_seconds() // 3600),
        ),
    )


def _actor(principal: Principal) -> AuditActor:
    return AuditActor(user_id=principal.user_id, roles=tuple(sorted(principal.roles)))


async def invite_user(
    deps: AuthDeps, principal: Principal, body: InviteUserRequest, *, now: datetime
) -> InvitedUser:
    """Create an invited user with `roles` and email them a link (FR-AUTH-04, FR-AUTH-06)."""
    require(principal.roles, AUTH_USER_MANAGE, Scope.ORG)
    user_id = await _create_invite(
        deps,
        principal.tenant_context,
        address=body.email,
        roles=sorted(role.value for role in body.roles),
        invited_by=principal.user_id,
        actor=_actor(principal),
        now=now,
    )
    return InvitedUser(id=user_id, email=body.email, status="invited", roles=body.roles)


async def invite_first_org_admin(
    deps: AuthDeps, organisation_id: uuid.UUID, address: str, *, now: datetime
) -> uuid.UUID:
    """Invite a new organisation's first Org Admin (FR-AUTH-11, journey J1).

    Called by the platform module when a Super Admin creates a tenant. The Super
    Admin is not a user of the organisation, so the invite records no inviter and
    the audit entry no actor user, only the Super Admin role. Raises `Conflict` if
    the address already has an account.
    """
    return await _create_invite(
        deps,
        TenantContext(organisation_id),
        address=address,
        roles=[Role.ORG_ADMIN.value],
        invited_by=None,
        actor=AuditActor(user_id=None, roles=SUPER_ADMIN_ROLES),
        now=now,
    )


async def email_available(deps: AuthDeps, address: str) -> bool:
    """Whether `address` has no account in any organisation (emails are global, DB-01)."""
    async with deps.db.pre_tenant_transaction() as session:
        return await repository.user_by_email(session, address) is None


async def _create_invite(
    deps: AuthDeps,
    context: TenantContext,
    *,
    address: str,
    roles: list[str],
    invited_by: uuid.UUID | None,
    actor: AuditActor,
    now: datetime,
) -> uuid.UUID:
    async with deps.db.transaction(context) as session:
        user_id = await invite_in_transaction(
            deps,
            session,
            context,
            address=address,
            roles=roles,
            invited_by=invited_by,
            actor=actor,
            now=now,
        )
    await email.nudge_sender(deps.queue)
    return user_id


async def invite_in_transaction(
    deps: AuthDeps,
    session: AsyncSession,
    context: TenantContext,
    *,
    address: str,
    roles: list[str],
    invited_by: uuid.UUID | None,
    actor: AuditActor,
    now: datetime,
) -> uuid.UUID:
    """Create an invited user with `roles`, queue the invite email and audit it, all
    in the caller's transaction, so they commit or roll back with the caller's change.

    Used by `employees` to invite a new employee (API §5.2, API-22). The caller
    checks its own permission, and calls `email.nudge_sender` after committing.
    Raises `Conflict` if the address already has an account in any organisation.
    """
    user_id = await repository.insert_invited_user(session, context.organisation_id, address)
    if user_id is None:
        raise Conflict(EMAIL_TAKEN)
    await repository.grant_roles(
        session,
        organisation_id=context.organisation_id,
        user_id=user_id,
        roles=roles,
        granted_by=invited_by,
    )
    await _send_invite(deps, session, context, user_id=user_id, invited_by=invited_by, now=now)
    await audit.record(
        session,
        actor=actor,
        action="auth.user.invite",
        entity_type="user",
        entity_id=user_id,
        changes={"roles": roles},
    )
    return user_id


async def resend_invite(
    deps: AuthDeps, principal: Principal, user_id: uuid.UUID, *, now: datetime
) -> None:
    """Send a new invite link; the previous one stops working."""
    require(principal.roles, AUTH_INVITE_RESEND, Scope.ORG)
    context = principal.tenant_context
    async with deps.db.transaction(context) as session:
        # RLS hides other organisations' users, so their IDs are 404 (FR-AUTH-07).
        target = await repository.invite_target(session, user_id)
        if target is None:
            raise NotFound
        if target.status != "invited":
            raise Conflict(NOT_INVITED)
        await _send_invite(
            deps, session, context, user_id=user_id, invited_by=principal.user_id, now=now
        )
        await audit.record(
            session,
            actor=_actor(principal),
            action="auth.invite.resend",
            entity_type="user",
            entity_id=user_id,
        )
    await email.nudge_sender(deps.queue)


@dataclass(frozen=True, slots=True)
class _OpenInvite:
    context: TenantContext
    user_id: uuid.UUID
    target: InviteTarget


async def _open_invite(deps: AuthDeps, token_hash: bytes) -> _OpenInvite | None:
    """The invite a link belongs to, if the link works and the invite is still open."""
    async with deps.db.pre_tenant_transaction() as session:
        found = await repository.user_token(session, token_hash, INVITE_PURPOSE)
    if found is None:
        return None
    context = TenantContext(found.organisation_id, found.user_id)
    async with deps.db.transaction(context) as session:
        target = await repository.invite_target(session, found.user_id)
    if target is None or target.status != "invited" or target.organisation_status != "active":
        return None
    return _OpenInvite(context, found.user_id, target)


async def invite_details(deps: AuthDeps, *, token: str, client: ClientInfo) -> InviteDetails:
    """The email and organisation an invite link is for; 404 if it does not work."""
    await ratelimit.hit(deps.redis, ratelimit.RECOVERY_PER_IP, client.ip)
    opened = await _open_invite(deps, hash_opaque_token(token))
    if opened is None:
        raise NotFound
    return InviteDetails(
        email=opened.target.email, organisation_name=opened.target.organisation_name
    )


async def accept_invite(deps: AuthDeps, *, token: str, password: str, client: ClientInfo) -> None:
    """Set the first password and activate the user (FR-AUTH-04)."""
    await ratelimit.hit(deps.redis, ratelimit.RECOVERY_PER_IP, client.ip)
    _check_new_password(password, field="password")
    token_hash = hash_opaque_token(token)
    opened = await _open_invite(deps, token_hash)
    if opened is None:
        raise ValidationError(INVALID_LINK)
    user_id = opened.user_id
    password_hash = hash_password(password)
    async with deps.db.transaction(opened.context) as session:
        # Used and activated in one transaction, as for a reset.
        if not await repository.consume_user_token(session, token_hash, INVITE_PURPOSE):
            raise ValidationError(INVALID_LINK)
        if not await repository.activate_invited_user(session, user_id, password_hash):
            raise ValidationError(INVALID_LINK)
        await audit.record(
            session,
            actor=AuditActor(user_id=user_id),
            action="auth.invite.accept",
            entity_type="user",
            entity_id=user_id,
            ip_address=client.audit_ip,
            user_agent=client.user_agent,
        )


# --- The signed-in user and the privacy notice ------------------------------------------

STALE_NOTICE = "The privacy notice has changed. Reload it and acknowledge the new version."


@cache
def privacy_notice_text() -> str:
    """The current notice (API-15): one platform-wide text, versioned with the code."""
    return resources.files("app.core").joinpath("data/privacy_notice.md").read_text("utf-8")


async def get_me(deps: AuthDeps, principal: Principal | PlatformPrincipal) -> MeResponse:
    """The caller's account, organisation, roles, effective permissions and privacy
    status (API §5.1). Permissions come from the roles in the database."""
    if isinstance(principal, PlatformPrincipal):
        return await _platform_admin_me(deps, principal)
    async with deps.db.transaction(principal.tenant_context) as session:
        row = await repository.me(session, principal.user_id)
        acknowledged = await repository.acknowledged_at(
            session, principal.user_id, PRIVACY_NOTICE_VERSION
        )
    if row is None:
        raise Unauthenticated
    permissions = effective_permissions(principal.roles)
    return MeResponse(
        id=principal.user_id,
        email=row.email,
        status=row.status,
        organisation=OrganisationSummary(id=row.organisation_id, name=row.organisation_name),
        roles=sorted(principal.roles),
        permissions={key: sorted(scopes) for key, scopes in sorted(permissions.items())},
        employee_id=None,
        privacy_notice=PrivacyStatus(
            notice_version=PRIVACY_NOTICE_VERSION,
            acknowledged=acknowledged is not None,
            acknowledged_at=acknowledged,
        ),
        password_change_required=False,
    )


async def _platform_admin_me(deps: AuthDeps, principal: PlatformPrincipal) -> MeResponse:
    # A Super Admin has no organisation and no privacy gate (API-17).
    admin = await load_platform_admin_state(deps.db, principal.user_id)
    if admin is None:
        raise Unauthenticated
    permissions = effective_permissions(principal.roles)
    return MeResponse(
        id=principal.user_id,
        email=admin.email,
        status=admin.status,
        organisation=None,
        roles=sorted(principal.roles),
        permissions={key: sorted(scopes) for key, scopes in sorted(permissions.items())},
        employee_id=None,
        privacy_notice=None,
        password_change_required=admin.password_change_required,
    )


async def get_privacy_notice(deps: AuthDeps, principal: Principal) -> PrivacyNotice:
    async with deps.db.transaction(principal.tenant_context) as session:
        acknowledged = await repository.acknowledged_at(
            session, principal.user_id, PRIVACY_NOTICE_VERSION
        )
    return PrivacyNotice(
        version=PRIVACY_NOTICE_VERSION, body=privacy_notice_text(), acknowledged_at=acknowledged
    )


async def acknowledge_privacy_notice(
    deps: AuthDeps, principal: Principal, body: AcknowledgeNoticeRequest
) -> None:
    """Record that the caller acknowledged the current notice (FR-CMP-01).

    Only the current version can be acknowledged: an older one is 409, so the
    record always matches a text the user was shown.
    """
    if body.notice_version != PRIVACY_NOTICE_VERSION:
        raise Conflict(STALE_NOTICE)
    async with deps.db.transaction(principal.tenant_context) as session:
        await repository.acknowledge(
            session, principal.organisation_id, principal.user_id, PRIVACY_NOTICE_VERSION
        )
    # The cached session state says "not acknowledged"; drop it so access opens now.
    await evict_principal(deps.redis, principal.tenant_context)


# --- Users and roles ------------------------------------------------------------------

STALE_USER = "This user has changed since you loaded it. Reload and try again."
OWN_ADMIN_ROLE = "You cannot remove your own Org Admin role."
OWN_ACCOUNT = "You cannot deactivate your own account."


def _summary(row: UserRow) -> UserSummary:
    return UserSummary(
        id=row.id,
        email=row.email,
        status=UserStatus(row.status),
        roles=[Role(role) for role in row.roles],
        last_login_at=row.last_login_at,
        created_at=row.created_at,
        version=row.token_version,
    )


async def list_users(
    deps: AuthDeps,
    principal: Principal,
    *,
    page: int,
    page_size: int,
    statuses: list[UserStatus],
    sort: UserSort,
) -> Page[UserSummary]:
    """The organisation's users with status and roles (FR-AUTH-06)."""
    require(principal.roles, AUTH_USER_READ, Scope.ORG)
    async with deps.db.transaction(principal.tenant_context) as session:
        rows, total = await repository.list_users(
            session,
            statuses=[status.value for status in statuses],
            sort=sort.value,
            limit=page_size,
            offset=(page - 1) * page_size,
        )
    return Page(items=[_summary(row) for row in rows], page=page, page_size=page_size, total=total)


async def _target(session: AsyncSession, user_id: uuid.UUID) -> UserRow:
    # RLS hides other organisations' users, so their IDs are 404 (FR-AUTH-07).
    row = await repository.user(session, user_id)
    if row is None:
        raise NotFound
    return row


async def replace_roles(
    deps: AuthDeps, principal: Principal, user_id: uuid.UUID, body: ReplaceRolesRequest
) -> UserSummary:
    """Replace a user's roles (FR-AUTH-06, FR-AUTH-09). Their access tokens stop
    working at once; a refresh issues one with the new roles."""
    require(principal.roles, AUTH_USER_MANAGE, Scope.ORG)
    roles = sorted(role.value for role in body.roles)
    context = principal.tenant_context
    async with deps.db.transaction(context) as session:
        target = await _target(session, user_id)
        if list(target.roles) == roles:
            return _summary(target)  # API §2.4: repeating a command changes nothing
        if user_id == principal.user_id and Role.ORG_ADMIN not in body.roles:
            raise Conflict(OWN_ADMIN_ROLE)
        # `token_version` is the user's version (API-16); the update checks it again.
        if body.version != target.token_version or not await repository.bump_version(
            session, user_id, body.version
        ):
            raise Conflict(STALE_USER)
        await repository.replace_roles(
            session,
            organisation_id=principal.organisation_id,
            user_id=user_id,
            roles=roles,
            granted_by=principal.user_id,
        )
        await audit.record(
            session,
            actor=_actor(principal),
            action="auth.user.roles_change",
            entity_type="user",
            entity_id=user_id,
            changes=audit.summarise_changes({"roles": list(target.roles)}, {"roles": roles}),
        )
        updated = await _target(session, user_id)
    await evict_principal(deps.redis, TenantContext(principal.organisation_id, user_id))
    return _summary(updated)


async def deactivate_in_transaction(
    session: AsyncSession, user_id: uuid.UUID, *, actor: AuditActor
) -> bool:
    """Deactivate a user in the caller's transaction: bump `token_version`, revoke
    refresh tokens and audit it. False if the user was already deactivated.

    Used by `employees` when an employee exits (API §5.2, API-29). The caller checks
    its own permission and, after committing, clears the cached session state with
    `evict_principal` so access ends at once.
    """
    target = await _target(session, user_id)
    if target.status == UserStatus.DEACTIVATED:
        return False
    if not await repository.bump_version(session, user_id, target.token_version):
        raise Conflict(STALE_USER)
    await repository.set_status(session, user_id, UserStatus.DEACTIVATED)
    await repository.revoke_user_refresh_tokens(session, user_id)
    await audit.record(
        session,
        actor=actor,
        action="auth.user.deactivate",
        entity_type="user",
        entity_id=user_id,
        changes=audit.summarise_changes(
            {"status": target.status}, {"status": UserStatus.DEACTIVATED.value}
        ),
    )
    return True


async def deactivate_user(deps: AuthDeps, principal: Principal, user_id: uuid.UUID) -> UserSummary:
    """Deactivate a user: their sessions end at once (FR-AUTH-09)."""
    require(principal.roles, AUTH_USER_MANAGE, Scope.ORG)
    context = principal.tenant_context
    async with deps.db.transaction(context) as session:
        target = await _target(session, user_id)
        if target.status == UserStatus.DEACTIVATED:
            return _summary(target)
        if user_id == principal.user_id:
            raise Conflict(OWN_ACCOUNT)
        await deactivate_in_transaction(session, user_id, actor=_actor(principal))
        updated = await _target(session, user_id)
    await evict_principal(deps.redis, TenantContext(principal.organisation_id, user_id))
    return _summary(updated)


async def reactivate_user(deps: AuthDeps, principal: Principal, user_id: uuid.UUID) -> UserSummary:
    """Reactivate a user. One who never set a password goes back to `invited` and
    needs a new invite (API-16)."""
    require(principal.roles, AUTH_USER_MANAGE, Scope.ORG)
    context = principal.tenant_context
    async with deps.db.transaction(context) as session:
        target = await _target(session, user_id)
        if target.status != UserStatus.DEACTIVATED:
            return _summary(target)
        status = UserStatus.ACTIVE if target.has_password else UserStatus.INVITED
        await repository.set_status(session, user_id, status)
        await audit.record(
            session,
            actor=_actor(principal),
            action="auth.user.reactivate",
            entity_type="user",
            entity_id=user_id,
            changes=audit.summarise_changes({"status": target.status}, {"status": status.value}),
        )
        updated = await _target(session, user_id)
    await evict_principal(deps.redis, TenantContext(principal.organisation_id, user_id))
    return _summary(updated)
