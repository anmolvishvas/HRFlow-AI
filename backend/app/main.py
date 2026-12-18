"""FastAPI application factory (ARCHITECTURE §3, §4)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core import health, jobs
from app.core.config import Settings, get_settings
from app.core.db import create_database, create_platform_database
from app.core.errors import register_error_handlers
from app.core.logging import RequestContextMiddleware, configure_logging
from app.core.redis import create_redis
from app.core.routing import API_PREFIX
from app.modules.auth.api import me_router, users_router
from app.modules.auth.api import router as auth_router
from app.modules.employees.api import router as employees_router
from app.modules.organisation.api import router as organisation_router
from app.modules.organisation.api import structure_router
from app.modules.platform.api import router as platform_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.db = create_database(settings)
        app.state.platform_db = create_platform_database(settings)
        app.state.redis = create_redis(settings)
        app.state.queue = jobs.create_queue(settings)
        try:
            yield
        finally:
            await jobs.close_queue(app.state.queue)
            await app.state.redis.aclose()
            await app.state.platform_db.dispose()
            await app.state.db.dispose()

    docs = settings.docs_enabled
    app = FastAPI(
        title="HRFlow AI API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(health.router)
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(me_router)
    app.include_router(organisation_router)
    app.include_router(structure_router)
    app.include_router(employees_router)
    app.include_router(jobs.router)
    app.include_router(platform_router)
    return app
