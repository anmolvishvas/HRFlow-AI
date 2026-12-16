"""Pre-tenant auth functions (DATABASE §8.4, §8.5), called as the app role.

Login, refresh, invites and resets run before a tenant context exists, so these
tests call the functions with no `app.org_id` set, as the auth service will.
"""

import hashlib
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Connection, Engine, Row, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.usefixtures("clean_database")

LATER = datetime.now(UTC) + timedelta(days=7)
EARLIER = datetime.now(UTC) - timedelta(minutes=1)


def token_hash(label: str) -> bytes:
    return hashlib.sha256(f"{label}-{uuid.uuid4()}".encode()).digest()


@dataclass(frozen=True)
class People:
    org_id: uuid.UUID
    user_id: uuid.UUID
    email: str
    admin_id: uuid.UUID


@pytest.fixture
def people(owner_engine: Engine, platform_engine: Engine, app_engine: Engine) -> People:
    with platform_engine.begin() as connection:
        org_id = connection.execute(
            text("""
                INSERT INTO organisations (name, slug) VALUES ('Auth Org', 'auth-org')
                RETURNING id
            """)
        ).scalar_one()
    with app_engine.begin() as connection:
        connection.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        user_id = connection.execute(
            text("""
                INSERT INTO users (organisation_id, email, status, token_version)
                VALUES (:o, 'Asha.Rao@example.test', 'active', 4) RETURNING id
            """),
            {"o": org_id},
        ).scalar_one()
    # Super Admin rows have no organisation, so no tenant context can create them.
    with owner_engine.begin() as connection:
        admin_id = connection.execute(
            text("""
                INSERT INTO users (email, status, is_platform_admin)
                VALUES ('platform.admin@example.test', 'active', true) RETURNING id
            """)
        ).scalar_one()
    return People(org_id, user_id, "Asha.Rao@example.test", admin_id)


@pytest.fixture
def app(app_engine: Engine) -> Iterator[Connection]:
    """The app role with no tenant context."""
    with app_engine.begin() as connection:
        yield connection


def call(connection: Connection, sql: str, **params: object) -> list[Row[tuple[object, ...]]]:
    return list(connection.execute(text(sql), params).all())


def scalar(connection: Connection, sql: str, **params: object) -> object:
    return connection.execute(text(sql), params).scalar_one()


# --- Direct access is closed ----------------------------------------------------


@pytest.mark.parametrize("table", ["refresh_tokens", "user_tokens"])
def test_app_role_cannot_touch_token_tables_directly(app_engine: Engine, table: str) -> None:
    # Table names come from the fixed parametrize list above, never from input.
    for statement in (f"SELECT 1 FROM {table}", f"DELETE FROM {table}"):  # noqa: S608
        with app_engine.connect() as connection, pytest.raises(ProgrammingError):
            connection.execute(text(statement))


def test_platform_role_cannot_call_auth_functions(platform_engine: Engine) -> None:
    with platform_engine.connect() as connection, pytest.raises(ProgrammingError):
        connection.execute(text("SELECT * FROM auth_user_by_email('a@example.test')"))


# --- Users ------------------------------------------------------------------------


def test_user_lookup_by_email_ignores_case_and_needs_no_context(
    people: People, app: Connection
) -> None:
    rows = call(app, "SELECT * FROM auth_user_by_email(:e)", e="asha.rao@EXAMPLE.test")
    assert len(rows) == 1
    row = rows[0]._mapping
    assert set(row) == {
        "id",
        "organisation_id",
        "password_hash",
        "status",
        "token_version",
        "is_platform_admin",
    }
    assert (row["id"], row["organisation_id"], row["token_version"]) == (
        people.user_id,
        people.org_id,
        4,
    )


def test_user_lookup_finds_super_admin_and_not_unknown_emails(
    people: People, app: Connection
) -> None:
    admin = call(app, "SELECT * FROM auth_user_by_email('platform.admin@example.test')")
    assert admin[0]._mapping["organisation_id"] is None
    assert admin[0]._mapping["is_platform_admin"] is True
    assert call(app, "SELECT * FROM auth_user_by_email('nobody@example.test')") == []


# --- Refresh tokens ---------------------------------------------------------------


def issue_refresh(app: Connection, user_id: uuid.UUID, h: bytes, agent: str = "UA") -> object:
    return scalar(
        app,
        "SELECT auth_issue_refresh_token(:u, :h, :x, :a)",
        u=user_id,
        h=h,
        x=LATER,
        a=agent,
    )


def lookup_refresh(app: Connection, h: bytes) -> dict[str, object]:
    rows = call(app, "SELECT * FROM auth_refresh_token(:h)", h=h)
    assert len(rows) == 1
    return dict(rows[0]._mapping)


def test_issue_takes_the_organisation_from_the_user(people: People, app: Connection) -> None:
    h = token_hash("login")
    token_id = issue_refresh(app, people.user_id, h)
    row = lookup_refresh(app, h)
    assert row["id"] == token_id
    assert row["organisation_id"] == people.org_id
    assert row["user_id"] == people.user_id
    assert row["user_status"] == "active"
    assert row["user_token_version"] == 4
    assert row["revoked_at"] is None


def test_super_admin_session_has_no_organisation(people: People, app: Connection) -> None:
    h = token_hash("admin")
    issue_refresh(app, people.admin_id, h)
    assert lookup_refresh(app, h)["organisation_id"] is None


def test_issue_for_unknown_user_creates_nothing(people: People, app: Connection) -> None:
    assert issue_refresh(app, uuid.uuid4(), token_hash("ghost")) is None


def test_user_agent_is_truncated(people: People, app: Connection, owner_engine: Engine) -> None:
    token_id = issue_refresh(app, people.user_id, token_hash("ua"), agent="x" * 500)
    app.commit()
    with owner_engine.connect() as connection:
        stored = connection.execute(
            text("SELECT char_length(user_agent) FROM refresh_tokens WHERE id = :i"),
            {"i": token_id},
        ).scalar_one()
    assert stored == 300


def test_each_login_starts_a_new_family(people: People, app: Connection) -> None:
    first, second = token_hash("a"), token_hash("b")
    issue_refresh(app, people.user_id, first)
    issue_refresh(app, people.user_id, second)
    assert lookup_refresh(app, first)["family_id"] != lookup_refresh(app, second)["family_id"]


def test_rotation_replaces_the_token_within_its_family(people: People, app: Connection) -> None:
    old, new = token_hash("old"), token_hash("new")
    old_id = issue_refresh(app, people.user_id, old)
    new_id = scalar(
        app, "SELECT auth_rotate_refresh_token(:i, :h, :x, 'UA')", i=old_id, h=new, x=LATER
    )
    old_row, new_row = lookup_refresh(app, old), lookup_refresh(app, new)
    assert new_row["id"] == new_id
    assert new_row["family_id"] == old_row["family_id"]
    assert new_row["organisation_id"] == people.org_id
    assert old_row["revoked_at"] is not None
    assert old_row["replaced_by_id"] == new_id


def test_a_rotated_token_cannot_be_rotated_again(people: People, app: Connection) -> None:
    old_id = issue_refresh(app, people.user_id, token_hash("old"))
    rotate = "SELECT auth_rotate_refresh_token(:i, :h, :x, 'UA')"
    assert scalar(app, rotate, i=old_id, h=token_hash("n1"), x=LATER) is not None
    assert scalar(app, rotate, i=old_id, h=token_hash("n2"), x=LATER) is None


def test_an_expired_token_cannot_be_rotated(people: People, app: Connection) -> None:
    token_id = scalar(
        app,
        "SELECT auth_issue_refresh_token(:u, :h, :x, 'UA')",
        u=people.user_id,
        h=token_hash("expired"),
        x=EARLIER,
    )
    rotated = scalar(
        app,
        "SELECT auth_rotate_refresh_token(:i, :h, :x, 'UA')",
        i=token_id,
        h=token_hash("n"),
        x=LATER,
    )
    assert rotated is None


def test_revoking_a_family_leaves_other_logins_alone(people: People, app: Connection) -> None:
    a1, a2, b = token_hash("a1"), token_hash("a2"), token_hash("b")
    a1_id = issue_refresh(app, people.user_id, a1)
    scalar(app, "SELECT auth_rotate_refresh_token(:i, :h, :x, 'UA')", i=a1_id, h=a2, x=LATER)
    issue_refresh(app, people.user_id, b)
    family = lookup_refresh(app, a2)["family_id"]
    # Only a2 is still live in that family; a1 was revoked by rotation.
    assert scalar(app, "SELECT auth_revoke_refresh_family(:f)", f=family) == 1
    assert lookup_refresh(app, a2)["revoked_at"] is not None
    assert lookup_refresh(app, b)["revoked_at"] is None


def test_revoking_a_users_tokens_ends_every_session(people: People, app: Connection) -> None:
    mine = [token_hash("m1"), token_hash("m2")]
    for h in mine:
        issue_refresh(app, people.user_id, h)
    admin = token_hash("admin")
    issue_refresh(app, people.admin_id, admin)
    assert scalar(app, "SELECT auth_revoke_user_refresh_tokens(:u)", u=people.user_id) == 2
    assert all(lookup_refresh(app, h)["revoked_at"] is not None for h in mine)
    assert lookup_refresh(app, admin)["revoked_at"] is None


# --- Invite and reset tokens ------------------------------------------------------


def issue_user_token(
    app: Connection,
    user_id: uuid.UUID,
    h: bytes,
    purpose: str = "invite",
    expires: datetime = LATER,
) -> object:
    return scalar(
        app,
        "SELECT auth_issue_user_token(:u, :p, :h, :x, NULL)",
        u=user_id,
        p=purpose,
        h=h,
        x=expires,
    )


def peek(app: Connection, h: bytes, purpose: str = "invite") -> list[Row[tuple[object, ...]]]:
    return call(app, "SELECT * FROM auth_user_token(:h, :p)", h=h, p=purpose)


def consume(app: Connection, h: bytes, purpose: str = "invite") -> list[Row[tuple[object, ...]]]:
    return call(app, "SELECT * FROM auth_consume_user_token(:h, :p)", h=h, p=purpose)


def test_user_token_is_valid_for_its_purpose_only(people: People, app: Connection) -> None:
    h = token_hash("invite")
    token_id = issue_user_token(app, people.user_id, h)
    rows = peek(app, h)
    assert [(r.id, r.organisation_id, r.user_id) for r in rows] == [
        (token_id, people.org_id, people.user_id)
    ]
    assert peek(app, h, "password_reset") == []
    assert consume(app, h, "password_reset") == []


def test_user_token_can_be_used_once(people: People, app: Connection) -> None:
    h = token_hash("reset")
    issue_user_token(app, people.user_id, h, "password_reset")
    assert [r.user_id for r in consume(app, h, "password_reset")] == [people.user_id]
    assert consume(app, h, "password_reset") == []
    assert peek(app, h, "password_reset") == []


def test_expired_user_token_is_neither_valid_nor_usable(people: People, app: Connection) -> None:
    h = token_hash("stale")
    issue_user_token(app, people.user_id, h, expires=EARLIER)
    assert peek(app, h) == []
    assert consume(app, h) == []


def test_new_user_token_supersedes_earlier_ones_of_the_same_purpose(
    people: People, app: Connection
) -> None:
    first, reset, second = token_hash("first"), token_hash("reset"), token_hash("second")
    issue_user_token(app, people.user_id, first)
    issue_user_token(app, people.user_id, reset, "password_reset")
    issue_user_token(app, people.user_id, second)
    assert peek(app, first) == []
    assert len(peek(app, second)) == 1
    assert len(peek(app, reset, "password_reset")) == 1


def test_super_admin_and_unknown_users_get_no_user_token(people: People, app: Connection) -> None:
    assert issue_user_token(app, people.admin_id, token_hash("admin")) is None
    assert issue_user_token(app, uuid.uuid4(), token_hash("ghost")) is None


def test_user_token_purpose_is_checked(people: People, app: Connection) -> None:
    with pytest.raises(IntegrityError):
        issue_user_token(app, people.user_id, token_hash("x"), "magic_link")
