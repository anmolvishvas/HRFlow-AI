"""The committed OpenAPI copy matches the backend (ARCHITECTURE §9.1, "Contract").

The frontend generates its API types from `frontend/openapi.json`, so a route or
schema change that is not exported there fails here, and a stale generated type
file fails the frontend job.
"""

from app.core.routing import API_PREFIX
from app.main import create_app
from app.openapi import FRONTEND_COPY, document, render
from tests.unit.test_route_permissions import SETTINGS


def test_paths_are_relative_to_the_api_prefix() -> None:
    spec = document(create_app(SETTINGS))
    assert spec["servers"] == [{"url": API_PREFIX}]
    assert "/auth/login" in spec["paths"]
    assert not any(path.startswith(API_PREFIX) for path in spec["paths"])


def test_committed_frontend_copy_matches_the_backend() -> None:
    expected = render(create_app(SETTINGS))
    assert FRONTEND_COPY.read_text(encoding="utf-8") == expected, (
        "frontend/openapi.json is stale: run "
        "`uv run python -m app.openapi ../frontend/openapi.json` in backend/, "
        "then `pnpm api:generate` in frontend/"
    )
