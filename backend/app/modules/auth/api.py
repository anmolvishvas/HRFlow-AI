"""HTTP routes for sign-in sessions, passwords, invites and users (API §5.1).

The refresh token lives only in an `HttpOnly; Secure; SameSite=Strict` cookie
scoped to `/api/v1/auth` (ARCHITECTURE §7.1). The cookie-authenticated routes
also require `X-Requested-With: HRFlow` and a same-origin `Origin` (API §2.8).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Path, Query, Request, Response, status

from app.core.auth import CurrentUser, SignedInAccount, SignedInUser
from app.core.config import Settings
from app.core.errors import Forbidden, Unauthenticated
from app.core.permissions import AUTH_INVITE_RESEND, AUTH_USER_MANAGE, AUTH_USER_READ
from app.core.ratelimit import client_ip
from app.core.routing import (
    API_PREFIX,
    AUTHENTICATED,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    PUBLIC,
    Page,
    declare,
    only_query_params,
)
from app.modules.auth import service
from app.modules.auth.schemas import (
    AcceptInviteRequest,
    AcknowledgeNoticeRequest,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    InviteDetails,
    InvitedUser,
    InviteUserRequest,
    LoginRequest,
    MeResponse,
    PrivacyNotice,
    ReplaceRolesRequest,
    ResetPasswordRequest,
    TokenResponse,
    UserSort,
    UserStatus,
    UserSummary,
)
from app.modules.auth.service import AuthDeps, ClientInfo, IssuedSession

AUTH_PATH = f"{API_PREFIX}/auth"
REFRESH_COOKIE = "hrflow_refresh"
CSRF_HEADER = "X-Requested-With"
CSRF_VALUE = "HRFlow"
USER_AGENT_MAX = 300

router = APIRouter(prefix=AUTH_PATH, tags=["auth"])
users_router = APIRouter(prefix=f"{API_PREFIX}/users", tags=["users"])
# /me and /privacy-notice/* work before the notice is acknowledged (API §3.2 step 4).
me_router = APIRouter(prefix=API_PREFIX, tags=["me"])


def _deps(request: Request) -> AuthDeps:
    state = request.app.state
    return AuthDeps(
        db=state.db,
        platform_db=state.platform_db,
        redis=state.redis,
        settings=state.settings,
        queue=state.queue,
    )


def _client(request: Request) -> ClientInfo:
    agent = request.headers.get("User-Agent")
    return ClientInfo(ip=client_ip(request), user_agent=agent[:USER_AGENT_MAX] if agent else None)


def _app_origin(settings: Settings) -> str:
    url = settings.app_base_url
    default_port = {"http": 80, "https": 443}.get(url.scheme)
    port = f":{url.port}" if url.port and url.port != default_port else ""
    return f"{url.scheme}://{url.host}{port}"


def require_same_origin(request: Request) -> None:
    """CSRF defence for the cookie-authenticated routes (ARCHITECTURE §7.1)."""
    if request.headers.get(CSRF_HEADER) != CSRF_VALUE:
        raise Forbidden
    if request.headers.get("Origin") != _app_origin(request.app.state.settings):
        raise Forbidden


def _session_response(
    response: Response, session: IssuedSession, settings: Settings
) -> TokenResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        session.refresh_token,
        max_age=int(settings.refresh_token_ttl.total_seconds()),
        path=AUTH_PATH,
        secure=True,
        httponly=True,
        samesite="strict",
    )
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=session.access_token, expires_in=session.expires_in)


@router.post("/login", openapi_extra=declare(PUBLIC))
async def login(body: LoginRequest, request: Request, response: Response) -> TokenResponse:
    deps = _deps(request)
    session = await service.login(
        deps,
        email=body.email,
        password=body.password,
        client=_client(request),
        now=datetime.now(UTC),
    )
    return _session_response(response, session, deps.settings)


@router.post(
    "/refresh",
    dependencies=[Depends(require_same_origin)],
    openapi_extra=declare(PUBLIC),
)
async def refresh(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> TokenResponse:
    deps = _deps(request)
    if not refresh_token:
        raise Unauthenticated
    session = await service.refresh(
        deps, refresh_token=refresh_token, client=_client(request), now=datetime.now(UTC)
    )
    return _session_response(response, session, deps.settings)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_same_origin)],
    openapi_extra=declare(PUBLIC),
)
async def logout(
    request: Request,
    response: Response,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
) -> None:
    await service.logout(_deps(request), refresh_token=refresh_token, client=_client(request))
    response.delete_cookie(
        REFRESH_COOKIE, path=AUTH_PATH, secure=True, httponly=True, samesite="strict"
    )


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra=declare(PUBLIC),
)
async def forgot_password(body: ForgotPasswordRequest, request: Request) -> Response:
    await service.forgot_password(
        _deps(request), email_address=body.email, client=_client(request), now=datetime.now(UTC)
    )
    # An empty body: the answer is the same whether or not the email has an account.
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    openapi_extra=declare(PUBLIC),
)
async def reset_password(body: ResetPasswordRequest, request: Request) -> None:
    await service.reset_password(
        _deps(request), token=body.token, new_password=body.new_password, client=_client(request)
    )


@router.post(
    "/password/change",
    status_code=status.HTTP_204_NO_CONTENT,
    openapi_extra=declare(AUTHENTICATED),
)
async def change_password(
    body: ChangePasswordRequest, request: Request, principal: SignedInAccount
) -> None:
    await service.change_password(
        _deps(request),
        principal,
        current_password=body.current_password,
        new_password=body.new_password,
        client=_client(request),
    )


@router.get("/invites/{token}", openapi_extra=declare(PUBLIC))
async def get_invite(
    token: Annotated[str, Path(min_length=1, max_length=128)], request: Request, response: Response
) -> InviteDetails:
    details = await service.invite_details(_deps(request), token=token, client=_client(request))
    response.headers["Cache-Control"] = "no-store"
    return details


@router.post(
    "/invites/accept",
    status_code=status.HTTP_204_NO_CONTENT,
    openapi_extra=declare(PUBLIC),
)
async def accept_invite(body: AcceptInviteRequest, request: Request) -> None:
    await service.accept_invite(
        _deps(request), token=body.token, password=body.password, client=_client(request)
    )


@users_router.post(
    "/invite",
    status_code=status.HTTP_201_CREATED,
    openapi_extra=declare(AUTH_USER_MANAGE),
)
async def invite_user(
    body: InviteUserRequest, request: Request, principal: CurrentUser
) -> InvitedUser:
    return await service.invite_user(_deps(request), principal, body, now=datetime.now(UTC))


@users_router.post(
    "/{user_id}/resend-invite",
    status_code=status.HTTP_202_ACCEPTED,
    openapi_extra=declare(AUTH_INVITE_RESEND),
)
async def resend_invite(
    user_id: Annotated[uuid.UUID, Path()], request: Request, principal: CurrentUser
) -> Response:
    await service.resend_invite(_deps(request), principal, user_id, now=datetime.now(UTC))
    return Response(status_code=status.HTTP_202_ACCEPTED)


@me_router.get("/me", openapi_extra=declare(AUTHENTICATED))
async def me(request: Request, response: Response, principal: SignedInAccount) -> MeResponse:
    response.headers["Cache-Control"] = "no-store"
    return await service.get_me(_deps(request), principal)


@me_router.get("/privacy-notice", openapi_extra=declare(AUTHENTICATED))
async def privacy_notice(request: Request, principal: SignedInUser) -> PrivacyNotice:
    return await service.get_privacy_notice(_deps(request), principal)


@me_router.post(
    "/privacy-notice/acknowledge",
    status_code=status.HTTP_204_NO_CONTENT,
    openapi_extra=declare(AUTHENTICATED),
)
async def acknowledge_privacy_notice(
    body: AcknowledgeNoticeRequest, request: Request, principal: SignedInUser
) -> None:
    await service.acknowledge_privacy_notice(_deps(request), principal, body)


@users_router.get(
    "",
    dependencies=[Depends(only_query_params("page", "page_size", "status", "sort"))],
    openapi_extra=declare(AUTH_USER_READ),
)
async def list_users(
    request: Request,
    principal: CurrentUser,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    status_filter: Annotated[list[UserStatus] | None, Query(alias="status")] = None,
    sort: UserSort = UserSort.CREATED_AT_DESC,
) -> Page[UserSummary]:
    return await service.list_users(
        _deps(request),
        principal,
        page=page,
        page_size=page_size,
        statuses=status_filter or [],
        sort=sort,
    )


@users_router.patch("/{user_id}/roles", openapi_extra=declare(AUTH_USER_MANAGE))
async def replace_roles(
    user_id: Annotated[uuid.UUID, Path()],
    body: ReplaceRolesRequest,
    request: Request,
    principal: CurrentUser,
) -> UserSummary:
    return await service.replace_roles(_deps(request), principal, user_id, body)


@users_router.post("/{user_id}/deactivate", openapi_extra=declare(AUTH_USER_MANAGE))
async def deactivate_user(
    user_id: Annotated[uuid.UUID, Path()], request: Request, principal: CurrentUser
) -> UserSummary:
    return await service.deactivate_user(_deps(request), principal, user_id)


@users_router.post("/{user_id}/reactivate", openapi_extra=declare(AUTH_USER_MANAGE))
async def reactivate_user(
    user_id: Annotated[uuid.UUID, Path()], request: Request, principal: CurrentUser
) -> UserSummary:
    return await service.reactivate_user(_deps(request), principal, user_id)
