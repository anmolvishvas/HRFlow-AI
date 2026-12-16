"""Health endpoints and the problem+json contract, against real Postgres and Redis."""

from fastapi.testclient import TestClient
from structlog.testing import capture_logs

from app.core.config import AppEnv, Settings
from app.main import create_app

PROBLEM = "application/problem+json"


def test_live_returns_ok_with_request_id(client: TestClient) -> None:
    response = client.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert len(response.headers["X-Request-ID"]) == 32


def test_client_request_id_is_echoed(client: TestClient) -> None:
    response = client.get("/api/v1/health/live", headers={"X-Request-ID": "01JF8ZQ3Q9V6K2M4"})
    assert response.headers["X-Request-ID"] == "01JF8ZQ3Q9V6K2M4"


def test_ready_when_database_and_redis_reachable(client: TestClient) -> None:
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_not_ready_when_redis_unreachable_returns_problem_without_details(
    settings: Settings,
) -> None:
    broken = settings.model_copy(update={"redis_url": "redis://127.0.0.1:1/0"})
    with TestClient(create_app(broken)) as client:
        response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"].endswith("/service-unavailable")
    assert "redis" not in response.text.lower()
    assert body["request_id"] == response.headers["X-Request-ID"]


def test_unknown_route_returns_problem_json(client: TestClient) -> None:
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    assert response.headers["content-type"] == PROBLEM
    assert response.json()["type"].endswith("/not-found")


def test_validation_errors_list_fields(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/api/v1/_test/items")
    async def items(page: int) -> dict[str, int]:
        return {"page": page}

    with TestClient(app) as client:
        response = client.get("/api/v1/_test/items", params={"page": "abc"})
    assert response.status_code == 422
    body = response.json()
    assert body["type"].endswith("/validation-error")
    assert body["errors"][0]["field"] == "page"


def test_unhandled_error_hides_internals(settings: Settings) -> None:
    app = create_app(settings)

    @app.get("/api/v1/_test/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/_test/boom")
    assert response.status_code == 500
    assert response.headers["content-type"] == PROBLEM
    assert "secret internal detail" not in response.text


def test_docs_disabled_in_production(settings: Settings) -> None:
    production = settings.model_copy(update={"app_env": AppEnv.PRODUCTION})
    with TestClient(create_app(production)) as client:
        assert client.get("/api/v1/docs").status_code == 404
        assert client.get("/api/v1/openapi.json").status_code == 404


def test_request_log_contains_route_template_and_no_query_string(client: TestClient) -> None:
    with capture_logs() as logs:
        client.get("/api/v1/health/live", params={"email": "someone@example.com"})
    entry = next(log for log in logs if log["event"] == "request")
    assert entry["route"] == "/api/v1/health/live"
    assert entry["status"] == 200
    assert "someone@example.com" not in str(logs)
