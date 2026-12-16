"""Change summaries never contain sensitive values (ARCHITECTURE §4.4, FR-AUD-01)."""

import datetime
from decimal import Decimal

from app.core.audit import CHANGED, summarise_changes


def test_unchanged_fields_are_left_out() -> None:
    assert summarise_changes({"name": "A", "grade": "L2"}, {"name": "A", "grade": "L2"}) == {}


def test_ordinary_fields_record_old_and_new_values() -> None:
    assert summarise_changes({"grade": "L2"}, {"grade": "L3"}) == {
        "grade": {"old": "L2", "new": "L3"}
    }


def test_sensitive_fields_record_only_that_they_changed() -> None:
    summary = summarise_changes(
        {"bank_account": "111122223333"},
        {"bank_account": "999988887777"},
        sensitive={"bank_account"},
    )
    assert summary == {"bank_account": CHANGED}


def test_unchanged_sensitive_field_is_left_out() -> None:
    assert summarise_changes({"pan": "X"}, {"pan": "X"}, sensitive={"pan"}) == {}


def test_added_and_removed_fields_are_recorded() -> None:
    assert summarise_changes({"old_field": 1}, {"new_field": 2}) == {
        "new_field": {"old": None, "new": 2},
        "old_field": {"old": 1, "new": None},
    }


def test_values_are_json_safe() -> None:
    summary = summarise_changes(
        {"ctc": Decimal("100.50"), "joined_on": datetime.date(2026, 1, 5)},
        {"ctc": Decimal("120.00"), "joined_on": datetime.date(2026, 2, 1)},
    )
    assert summary == {
        "ctc": {"old": "100.50", "new": "120.00"},
        "joined_on": {"old": "2026-01-05", "new": "2026-02-01"},
    }
