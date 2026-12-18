"""The org chart through the API, against real Postgres and Redis
(API §5.2, API-31; PRD FR-EMP-09)."""

import uuid

import pytest
from fastapi.testclient import TestClient
from httpx import Response

from app.modules.employees import service
from tests.integration.test_auth_sessions import Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_employee_profile_api import People, people
from tests.integration.test_employees_api import (
    EMPLOYEES,
    admin,
    create,
    hr,
    new_body,
    places,
    structure,
)
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, signed_in

__all__ = ["accounts", "admin", "api", "fresh_ip_limit", "hr", "people", "places"]

pytestmark = pytest.mark.usefixtures("clean_database")

CHART = f"{EMPLOYEES}/org-chart"


def chart(people: People, token: str = "", query: str = "") -> Response:
    response: Response = people.api.get(f"{CHART}{query}", headers=bearer(token or people.hr_token))
    return response


def person(people: People, name: str, status: str = "active", **overrides: object) -> str:
    employee_id = people.employee(
        first_name=name, work_email=f"{name.lower()}@example.test", employee_code=f"E-{name}",
        **overrides,
    )  # fmt: skip
    people.set_status(employee_id, status)
    return employee_id


def designation_title(people: People) -> str:
    response = people.api.get("/api/v1/designations?page_size=100", headers=bearer(people.hr_token))
    titles = {row["id"]: row["title"] for row in response.json()["items"]}
    title: str = titles[people.places["designation_id"]]
    return title


@pytest.fixture
def line(people: People) -> dict[str, str]:
    """Asha <- Bina <- Chirag, plus Dev on their own, and two people not on the chart."""
    asha = person(people, "Asha")
    bina = person(people, "Bina", "notice", manager_id=asha)
    chirag = person(people, "Chirag", manager_id=bina)
    dev = person(people, "Dev")
    person(people, "Esha", "onboarding", manager_id=asha)
    person(people, "Farah", "exited", manager_id=asha)
    return {"asha": asha, "bina": bina, "chirag": chirag, "dev": dev}


def test_every_role_sees_active_and_notice_employees_by_name(
    people: People, line: dict[str, str]
) -> None:
    title = designation_title(people)
    response = chart(people, people.token("employee"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["truncated"] is False
    assert [(node["name"], node["manager_id"]) for node in body["items"]] == [
        ("Asha Patel", None),
        ("Bina Patel", line["asha"]),
        ("Chirag Patel", line["bina"]),
        ("Dev Patel", None),
    ]
    assert {node["designation"] for node in body["items"]} == {title}
    assert set(body["items"][0]) == {"id", "name", "designation", "manager_id"}


def test_a_subtree_starts_with_its_root(people: People, line: dict[str, str]) -> None:
    response = chart(people, query=f"?root_id={line['bina']}")

    assert response.status_code == 200
    assert [node["id"] for node in response.json()["items"]] == [line["bina"], line["chirag"]]


def test_the_chart_is_capped(
    people: People, line: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "ORG_CHART_LIMIT", 2)

    body = chart(people, query=f"?root_id={line['chirag']}").json()
    capped = chart(people).json()

    assert (len(body["items"]), body["truncated"]) == (1, False)
    assert [node["id"] for node in capped["items"]] == [line["asha"], line["bina"]]
    assert capped["truncated"] is True


def test_a_deleted_designation_keeps_its_title(people: People, line: dict[str, str]) -> None:
    path = f"/api/v1/designations/{people.places['designation_id']}"
    title = designation_title(people)
    assert people.api.delete(path, headers=bearer(people.hr_token)).status_code == 204

    assert {node["designation"] for node in chart(people).json()["items"]} == {title}


def test_an_unusable_root_is_not_found(api: TestClient, accounts: Accounts, people: People) -> None:
    onboarding = person(people, "Gita", "onboarding")
    other_hr = add_member(accounts, accounts.create().org_id, "hr_manager")
    other_token, _ = signed_in(api, other_hr)
    other_id = create(api, other_token, new_body(structure(api, other_token))).json()["id"]

    for root in (onboarding, other_id, uuid.uuid4()):
        assert chart(people, query=f"?root_id={root}").status_code == 404


@pytest.mark.parametrize("query", ["?root_id=not-an-id", "?depth=2"])
def test_invalid_query_parameters_are_rejected(people: People, query: str) -> None:
    assert chart(people, query=query).status_code == 422


def test_the_chart_needs_a_signed_in_user(api: TestClient) -> None:
    assert api.get(CHART).status_code == 401
