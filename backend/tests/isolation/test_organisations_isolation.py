"""Organisation rows are visible only to their own tenant (DATABASE §8.3, FR-AUTH-07)."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

pytestmark = pytest.mark.usefixtures("clean_database")


def _create_organisation(platform_engine: Engine, slug: str) -> uuid.UUID:
    # Organisations are created by the platform role, as the Super Admin service will.
    with platform_engine.begin() as connection:
        org_id: uuid.UUID = connection.execute(
            text("INSERT INTO organisations (name, slug) VALUES (:name, :slug) RETURNING id"),
            {"name": f"Org {slug}", "slug": slug},
        ).scalar_one()
    return org_id


def _visible_ids(app_engine: Engine, org_id: uuid.UUID | None) -> set[uuid.UUID]:
    with app_engine.begin() as connection:
        if org_id is not None:
            connection.execute(
                text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": str(org_id)}
            )
        return set(connection.execute(text("SELECT id FROM organisations")).scalars())


def test_app_role_without_tenant_context_sees_no_organisations(
    app_engine: Engine, platform_engine: Engine
) -> None:
    _create_organisation(platform_engine, "org-a")
    assert _visible_ids(app_engine, None) == set()


def test_app_role_sees_only_its_own_organisation(
    app_engine: Engine, platform_engine: Engine
) -> None:
    org_a = _create_organisation(platform_engine, "org-a")
    org_b = _create_organisation(platform_engine, "org-b")
    assert _visible_ids(app_engine, org_a) == {org_a}
    assert _visible_ids(app_engine, org_b) == {org_b}


def test_tenant_context_does_not_leak_to_the_next_transaction(
    app_engine: Engine, platform_engine: Engine
) -> None:
    org_a = _create_organisation(platform_engine, "org-a")
    with app_engine.connect() as connection:
        with connection.begin():
            connection.execute(
                text("SELECT set_config('app.org_id', :org_id, true)"), {"org_id": str(org_a)}
            )
        with connection.begin():
            assert connection.execute(text("SELECT count(*) FROM organisations")).scalar() == 0


def test_app_role_cannot_create_organisations(app_engine: Engine) -> None:
    with pytest.raises(ProgrammingError, match="permission denied"), app_engine.begin() as conn:
        conn.execute(text("INSERT INTO organisations (name, slug) VALUES ('Org X', 'org-x')"))


def test_platform_role_sees_every_organisation(platform_engine: Engine) -> None:
    org_a = _create_organisation(platform_engine, "org-a")
    org_b = _create_organisation(platform_engine, "org-b")
    with platform_engine.connect() as connection:
        ids = set(connection.execute(text("SELECT id FROM organisations")).scalars())
    assert ids == {org_a, org_b}


@pytest.mark.parametrize("slug", ["ab", "Has-Caps", "under_score", "x" * 41])
def test_invalid_slug_is_rejected(platform_engine: Engine, slug: str) -> None:
    with pytest.raises(IntegrityError, match="ck_organisations_slug"):
        _create_organisation(platform_engine, slug)
