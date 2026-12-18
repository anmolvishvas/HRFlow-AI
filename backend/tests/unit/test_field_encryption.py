"""Field encryption (DATABASE §9.2, ARCHITECTURE §12.4, PRD NFR-SEC-05)."""

import base64
import uuid

import pytest

from app.core.config import parse_field_encryption_keys
from app.core.security import (
    NONCE_BYTES,
    TAG_BYTES,
    FieldCipher,
    FieldContext,
    FieldDecryptionError,
)

KEY_1 = bytes(range(32))
KEY_2 = bytes(range(32, 64))
ORG = uuid.UUID("00000000-0000-4000-8000-000000000001")
ROW = uuid.UUID("00000000-0000-4000-8000-000000000002")
CONTEXT = FieldContext("employee_sensitive", "pan_enc", ROW, ORG)
VALUE = "ABCDE1234F"  # synthetic, PAN-shaped


def cipher(active: int = 1, keys: dict[int, bytes] | None = None) -> FieldCipher:
    return FieldCipher(keys or {1: KEY_1, 2: KEY_2}, active)


def test_a_value_round_trips_in_the_stored_format() -> None:
    stored = cipher().encrypt(VALUE, CONTEXT)

    assert stored[0] == 1  # key ID first
    assert len(stored) == 1 + NONCE_BYTES + len(VALUE) + TAG_BYTES
    assert VALUE.encode() not in stored
    assert cipher().decrypt(stored, CONTEXT) == VALUE


def test_text_beyond_ascii_round_trips() -> None:
    address = "12, Navrangpura, अहमदाबाद"
    assert cipher().decrypt(cipher().encrypt(address, CONTEXT), CONTEXT) == address


def test_each_encryption_uses_a_new_nonce() -> None:
    first, second = (cipher().encrypt(VALUE, CONTEXT) for _ in range(2))
    assert first != second
    assert first[1 : 1 + NONCE_BYTES] != second[1 : 1 + NONCE_BYTES]


@pytest.mark.parametrize(
    "other",
    [
        FieldContext("employees", "pan_enc", ROW, ORG),
        FieldContext("employee_sensitive", "uan_enc", ROW, ORG),
        FieldContext("employee_sensitive", "pan_enc", uuid.uuid4(), ORG),
        FieldContext("employee_sensitive", "pan_enc", ROW, uuid.uuid4()),
    ],
    ids=["table", "column", "row", "organisation"],
)
def test_a_value_moved_to_another_place_fails(other: FieldContext) -> None:
    stored = cipher().encrypt(VALUE, CONTEXT)
    with pytest.raises(FieldDecryptionError, match="does not belong"):
        cipher().decrypt(stored, other)


@pytest.mark.parametrize("position", [0, 1, 1 + NONCE_BYTES, -1])
def test_a_changed_byte_fails(position: int) -> None:
    stored = bytearray(cipher().encrypt(VALUE, CONTEXT))
    stored[position] ^= 0x01  # flipping the key ID byte names key 0, which is unknown
    with pytest.raises(FieldDecryptionError):
        cipher().decrypt(bytes(stored), CONTEXT)


def test_a_truncated_value_fails() -> None:
    stored = cipher().encrypt(VALUE, CONTEXT)
    with pytest.raises(FieldDecryptionError, match="too short"):
        cipher().decrypt(stored[: 1 + NONCE_BYTES + TAG_BYTES - 1], CONTEXT)


def test_an_unknown_key_fails_without_revealing_anything() -> None:
    stored = cipher(active=2).encrypt(VALUE, CONTEXT)
    with pytest.raises(FieldDecryptionError) as raised:
        cipher(keys={1: KEY_1}).decrypt(stored, CONTEXT)
    assert str(raised.value) == "No key with ID 2 is configured"


def test_rotation_keeps_old_values_readable_and_marks_them() -> None:
    old = cipher(active=1).encrypt(VALUE, CONTEXT)
    rotated = cipher(active=2)

    assert rotated.decrypt(old, CONTEXT) == VALUE
    assert rotated.needs_reencryption(old)
    new = rotated.encrypt(VALUE, CONTEXT)
    assert new[0] == 2
    assert not rotated.needs_reencryption(new)


def test_the_active_key_must_be_configured() -> None:
    with pytest.raises(ValueError, match="active key"):
        FieldCipher({1: KEY_1}, 2)


# --- FIELD_ENCRYPTION_KEYS ------------------------------------------------------------


def encoded(key: bytes) -> str:
    return base64.b64encode(key).decode()


def test_keys_parse_from_the_environment_format() -> None:
    raw = f"1:{encoded(KEY_1)}, 255:{encoded(KEY_2)}"
    assert parse_field_encryption_keys(raw) == {1: KEY_1, 255: KEY_2}


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        ("", "entry 1 is not `id:base64key`"),
        (encoded(KEY_1), "entry 1 is not `id:base64key`"),
        (f"x:{encoded(KEY_1)}", "entry 1 is not `id:base64key`"),
        (f"0:{encoded(KEY_1)}", "entry 1: key IDs are 1 to 255"),
        (f"256:{encoded(KEY_1)}", "entry 1: key IDs are 1 to 255"),
        (f"1:{encoded(KEY_1)},1:{encoded(KEY_2)}", "entry 2: key ID 1 repeats"),
        ("1:not base64!", "entry 1: not base64"),
        (f"1:{encoded(KEY_1[:16])}", "entry 1: a key is 32 bytes"),
    ],
)
def test_malformed_keys_are_refused_without_echoing_them(raw: str, message: str) -> None:
    with pytest.raises(ValueError, match="FIELD_ENCRYPTION_KEYS") as raised:
        parse_field_encryption_keys(raw)
    assert message in str(raised.value)
    assert encoded(KEY_1) not in str(raised.value)
