import pytest

from app.core.logging import resolve_request_id


def test_accepts_well_formed_client_request_id() -> None:
    assert resolve_request_id("01JF8ZQ3Q9V6K2M4") == "01JF8ZQ3Q9V6K2M4"


@pytest.mark.parametrize("bad", [None, "", "short", "has spaces in it", "x" * 65, "<script>"])
def test_generates_request_id_for_missing_or_malformed_input(bad: str | None) -> None:
    generated = resolve_request_id(bad)
    assert generated != bad
    assert len(generated) == 32
