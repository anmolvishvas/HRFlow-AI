"""Departments, designations and locations through the API, against real Postgres
and Redis (API §5.2; PRD FR-EMP-02, §14)."""

import uuid
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import text

from tests.integration.test_auth_sessions import Account, Accounts, accounts, api, fresh_ip_limit
from tests.integration.test_invites import add_member
from tests.integration.test_password_recovery import bearer, field_errors, signed_in

__all__ = ["accounts", "api", "fresh_ip_limit"]

pytestmark = pytest.mark.usefixtures("clean_database")


@dataclass(frozen=True)
class Kind:
    path: str
    entity: str
    name: str  # the unique name field
    create: dict[str, object]
    change: dict[str, object]
    defaults: dict[str, object]  # fields the response adds to `create`

    def __str__(self) -> str:
        return self.entity


DEPARTMENTS = Kind(
    "/api/v1/departments", "department", "name", {"name": "Finance", "code": "FIN"},
    {"code": "FN"}, {},
)  # fmt: skip
DESIGNATIONS = Kind(
    "/api/v1/designations", "designation", "title", {"title": "Analyst", "level": 3},
    {"level": 4}, {},
)  # fmt: skip
LOCATIONS = Kind(
    "/api/v1/locations", "location", "name",
    {"name": "Head office", "city": "Ahmedabad", "state_code": "GJ"}, {"city": "Surat"},
    {"country_code": "IN"},
)  # fmt: skip
KINDS = pytest.mark.parametrize("kind", [DEPARTMENTS, DESIGNATIONS, LOCATIONS], ids=str)


def create(api: TestClient, token: str, kind: Kind, **overrides: object) -> Response:
    response: Response = api.post(
        kind.path, json={**kind.create, **overrides}, headers=bearer(token)
    )
    return response


def patch(api: TestClient, token: str, kind: Kind, row_id: object, body: object) -> Response:
    response: Response = api.patch(f"{kind.path}/{row_id}", json=body, headers=bearer(token))
    return response


def delete(api: TestClient, token: str, kind: Kind, row_id: object) -> Response:
    response: Response = api.delete(f"{kind.path}/{row_id}", headers=bearer(token))
    return response


def names(api: TestClient, token: str, kind: Kind, **params: object) -> list[object]:
    response = api.get(kind.path, params=params, headers=bearer(token))
    assert response.status_code == 200
    return [item[kind.name] for item in response.json()["items"]]


def audit_entries(accounts: Accounts, org_id: uuid.UUID, kind: Kind) -> list[tuple[object, ...]]:
    with accounts.tenant(org_id) as connection:
        rows = connection.execute(
            text(
                "SELECT action, entity_id, actor_user_id, changes FROM audit_logs "
                "WHERE entity_type = :entity ORDER BY id"
            ),
            {"entity": kind.entity},
        )
        return [tuple(row) for row in rows]


@pytest.fixture
def admin(api: TestClient, accounts: Accounts) -> tuple[Account, str]:
    account = accounts.create()
    access_token, _ = signed_in(api, account)
    return account, access_token


@pytest.fixture
def hr(api: TestClient, accounts: Accounts, admin: tuple[Account, str]) -> tuple[Account, str]:
    member = add_member(accounts, admin[0].org_id, "hr_manager")
    access_token, _ = signed_in(api, member)
    return member, access_token


# --- Create, change, delete -------------------------------------------------------


@KINDS
def test_hr_creates_changes_and_deletes_and_each_step_is_audited(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], kind: Kind
) -> None:
    member, token = hr

    created = create(api, token, kind)
    assert created.status_code == 201
    body = created.json()
    row_id = body.pop("id")
    assert body.pop("created_at")
    assert body.pop("updated_at")
    assert body == {**kind.create, **kind.defaults}

    changed = patch(api, token, kind, row_id, kind.change)
    assert changed.status_code == 200
    assert changed.json() == {
        **created.json(),
        **kind.change,
        "updated_at": changed.json()["updated_at"],
    }
    assert api.get(kind.path, headers=bearer(token)).json()["items"] == [changed.json()]

    assert delete(api, token, kind, row_id).status_code == 204
    assert names(api, token, kind) == []
    assert delete(api, token, kind, row_id).status_code == 404  # already deleted
    assert patch(api, token, kind, row_id, kind.change).status_code == 404

    ((field, new),) = kind.change.items()
    assert audit_entries(accounts, member.org_id, kind) == [
        (f"organisation.{kind.entity}.create", row_id, member.user_id, kind.create),
        (
            f"organisation.{kind.entity}.update",
            row_id,
            member.user_id,
            {field: {"old": kind.create[field], "new": new}},
        ),
        (f"organisation.{kind.entity}.delete", row_id, member.user_id, None),
    ]
    with accounts.tenant(member.org_id) as connection:
        actors = connection.execute(
            text(f"SELECT created_by, updated_by, deleted_at IS NOT NULL FROM {kind.entity}s")  # noqa: S608 - fixed names
        ).one()
    assert tuple(actors) == (member.user_id, member.user_id, True)


@KINDS
def test_org_admins_can_change_too(api: TestClient, admin: tuple[Account, str], kind: Kind) -> None:
    _, token = admin
    assert create(api, token, kind).status_code == 201


@KINDS
def test_sending_the_current_values_changes_nothing(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], kind: Kind
) -> None:
    member, token = hr
    created = create(api, token, kind).json()

    response = patch(api, token, kind, created["id"], kind.create)

    assert (response.status_code, response.json()) == (200, created)
    assert [entry[0] for entry in audit_entries(accounts, member.org_id, kind)] == [
        f"organisation.{kind.entity}.create"
    ]


def test_optional_fields_can_be_cleared(api: TestClient, hr: tuple[Account, str]) -> None:
    _, token = hr
    row_id = create(api, token, DEPARTMENTS).json()["id"]

    response = patch(api, token, DEPARTMENTS, row_id, {"code": None})

    assert (response.status_code, response.json()["code"]) == (200, None)


def test_names_are_tidied(api: TestClient, hr: tuple[Account, str]) -> None:
    _, token = hr
    response = create(api, token, DEPARTMENTS, name="  Human   Resources ")
    assert response.json()["name"] == "Human Resources"


# --- Names ---------------------------------------------------------------------------


@KINDS
def test_a_name_is_used_once_among_active_rows(
    api: TestClient, hr: tuple[Account, str], kind: Kind
) -> None:
    _, token = hr
    first = create(api, token, kind).json()
    second = create(api, token, kind, **{kind.name: "Other"}).json()

    taken = create(api, token, kind, **{kind.name: str(kind.create[kind.name]).upper()})
    renamed = patch(api, token, kind, second["id"], {kind.name: kind.create[kind.name]})

    for response in (taken, renamed):
        assert response.status_code == 409
        assert response.json()["detail"] == (
            f"A {kind.entity} with this {kind.name} already exists."
        )

    # A deleted row's name is free again (DB-17).
    assert delete(api, token, kind, first["id"]).status_code == 204
    assert create(api, token, kind).status_code == 201


def test_the_list_is_sorted_by_name_and_paged(api: TestClient, hr: tuple[Account, str]) -> None:
    _, token = hr
    for name in ("Sales", "admin", "Finance"):
        assert create(api, token, DEPARTMENTS, name=name, code=None).status_code == 201

    first = api.get(DEPARTMENTS.path, params={"page_size": 2}, headers=bearer(token)).json()

    assert [item["name"] for item in first["items"]] == ["admin", "Finance"]
    assert (first["page"], first["page_size"], first["total"]) == (1, 2, 3)
    assert names(api, token, DEPARTMENTS, page=2, page_size=2) == ["Sales"]


# --- Access --------------------------------------------------------------------------


@KINDS
@pytest.mark.parametrize("role", ["employee", "manager", "recruiter"])
def test_other_roles_read_but_cannot_change(
    api: TestClient,
    accounts: Accounts,
    hr: tuple[Account, str],
    kind: Kind,
    role: str,
) -> None:
    member, hr_token = hr
    row_id = create(api, hr_token, kind).json()["id"]
    token, _ = signed_in(api, add_member(accounts, member.org_id, role))

    assert names(api, token, kind) == [kind.create[kind.name]]
    assert create(api, token, kind, **{kind.name: "Other"}).status_code == 403
    assert patch(api, token, kind, row_id, kind.change).status_code == 403
    assert delete(api, token, kind, row_id).status_code == 403


@KINDS
def test_routes_need_a_signed_in_user(api: TestClient, kind: Kind) -> None:
    row = f"{kind.path}/{uuid.uuid4()}"
    assert api.get(kind.path).status_code == 401
    assert api.post(kind.path, json=kind.create).status_code == 401
    assert api.patch(row, json=kind.change).status_code == 401
    assert api.delete(row).status_code == 401


@KINDS
def test_another_organisations_rows_are_not_found(
    api: TestClient, accounts: Accounts, hr: tuple[Account, str], kind: Kind
) -> None:
    _, token = hr
    other_token, _ = signed_in(api, accounts.create())
    other_id = create(api, other_token, kind).json()["id"]

    assert names(api, token, kind) == []
    assert patch(api, token, kind, other_id, kind.change).status_code == 404
    assert delete(api, token, kind, other_id).status_code == 404
    assert create(api, token, kind).status_code == 201  # names are per organisation
    assert names(api, other_token, kind) == [kind.create[kind.name]]  # untouched


# --- Validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "body", "expected"),
    [
        (DEPARTMENTS, {"name": "   "}, [("name", "value_error")]),
        (DEPARTMENTS, {"name": "x" * 121}, [("name", "too_long")]),
        (DEPARTMENTS, {"name": "Sales", "code": "c" * 21}, [("code", "too_long")]),
        (DEPARTMENTS, {}, [("name", "missing")]),
        (DESIGNATIONS, {"title": "Lead", "level": 21}, [("level", "less_than_equal")]),
        (LOCATIONS, {"name": "Depot", "state_code": "IN-GJ"}, [("state_code", "value_error")]),
        (LOCATIONS, {"name": "Depot", "state_code": "gj"}, [("state_code", "value_error")]),
        (LOCATIONS, {"name": "Depot"}, [("state_code", "missing")]),
    ],
)
def test_create_validates_the_body(
    api: TestClient,
    hr: tuple[Account, str],
    kind: Kind,
    body: dict[str, object],
    expected: list[tuple[str, str]],
) -> None:
    _, token = hr
    response: Response = api.post(kind.path, json=body, headers=bearer(token))
    assert field_errors(response) == expected


@pytest.mark.parametrize(
    ("kind", "body", "expected"),
    [
        (DEPARTMENTS, {"name": None}, [("name", "value_error")]),
        (DESIGNATIONS, {"title": None}, [("title", "value_error")]),
        (LOCATIONS, {"state_code": None}, [("state_code", "value_error")]),
        (LOCATIONS, {"state_code": "XX"}, [("state_code", "value_error")]),
    ],
)
def test_change_validates_the_body(
    api: TestClient,
    hr: tuple[Account, str],
    kind: Kind,
    body: dict[str, object],
    expected: list[tuple[str, str]],
) -> None:
    _, token = hr
    row_id = create(api, token, kind).json()["id"]
    assert field_errors(patch(api, token, kind, row_id, body)) == expected


def test_lists_refuse_unknown_parameters(api: TestClient, hr: tuple[Account, str]) -> None:
    _, token = hr
    response = api.get(DEPARTMENTS.path, params={"q": "fin"}, headers=bearer(token))
    assert field_errors(response) == [("q", "unknown_parameter")]
