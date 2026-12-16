"""Liveness and readiness endpoints (API §13). Responses expose no internal details."""

import asyncio

import structlog
from fastapi import APIRouter, Request

from app.core.errors import ServiceUnavailable
from app.core.routing import API_PREFIX, PUBLIC, declare

router = APIRouter(prefix=f"{API_PREFIX}/health", tags=["health"])

READINESS_TIMEOUT_S = 3.0


@router.get("/live", openapi_extra=declare(PUBLIC))
async def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready", openapi_extra=declare(PUBLIC))
async def ready(request: Request) -> dict[str, str]:
    try:
        async with asyncio.timeout(READINESS_TIMEOUT_S):
            await request.app.state.db.ping()
            await request.app.state.redis.ping()
    except Exception as exc:
        structlog.get_logger("health").warning("not_ready", exc_type=type(exc).__name__)
        raise ServiceUnavailable from exc
    return {"status": "ok"}
