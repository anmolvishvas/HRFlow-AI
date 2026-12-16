import base64
import json
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app.core.errors import Unauthenticated
from app.core.security import (
    MAX_PASSWORD_LENGTH,
    PasswordIssue,
    decode_access_token,
    hash_opaque_token,
    hash_password,
    issue_access_token,
    new_opaque_token,
    password_issue,
    password_needs_rehash,
    verify_against_dummy,
    verify_password,
)

SECRET = "unit-test-secret-that-is-at-least-32-bytes"
OTHER_SECRET = "another-unit-test-secret-of-32-bytes-plus"
TTL = timedelta(minutes=15)


# --- Passwords -------------------------------------------------------------------


def test_password_hash_verifies_and_uses_argon2id() -> None:
    hashed = hash_password("correct horse battery")
    assert hashed.startswith("$argon2id$")
    assert verify_password(hashed, "correct horse battery")
    assert not verify_password(hashed, "correct horse batterz")
    assert not password_needs_rehash(hashed)


def test_same_password_hashes_differently() -> None:
    assert hash_password("correct horse battery") != hash_password("correct horse battery")


def test_malformed_hash_counts_as_mismatch() -> None:
    assert not verify_password("not-a-hash", "anything at all")


def test_dummy_verification_runs_without_error() -> None:
    verify_against_dummy("whatever the user typed")


@pytest.mark.parametrize(
    ("password", "issue"),
    [
        ("short9char", None),
        ("short9cha", PasswordIssue.TOO_SHORT),
        ("x" * MAX_PASSWORD_LENGTH, None),
        ("x" * (MAX_PASSWORD_LENGTH + 1), PasswordIssue.TOO_LONG),
        ("1234567890", PasswordIssue.TOO_COMMON),
        ("Password123", PasswordIssue.TOO_COMMON),
        ("QWERTYUIOP", PasswordIssue.TOO_COMMON),
        ("violet-harbour-lantern", None),
    ],
)
def test_password_policy(password: str, issue: PasswordIssue | None) -> None:
    assert password_issue(password) is issue


# --- Access tokens ---------------------------------------------------------------


def _issue(
    *, secret: str = SECRET, organisation_id: uuid.UUID | None = None, now: datetime | None = None
) -> tuple[str, uuid.UUID, uuid.UUID | None]:
    user_id = uuid.uuid4()
    token = issue_access_token(
        secret=secret,
        user_id=user_id,
        organisation_id=organisation_id,
        token_version=3,
        ttl=TTL,
        # Second precision, as stored in the token.
        now=now or datetime.now(UTC).replace(microsecond=0),
    )
    return token, user_id, organisation_id


def test_access_token_round_trip() -> None:
    now = datetime.now(UTC).replace(microsecond=0)
    org_id = uuid.uuid4()
    token, user_id, _ = _issue(organisation_id=org_id, now=now)
    claims = decode_access_token(token, secret=SECRET)
    assert claims.user_id == user_id
    assert claims.organisation_id == org_id
    assert claims.token_version == 3
    assert claims.issued_at == now
    assert claims.expires_at == now + TTL
    assert len(claims.token_id) == 32


def test_token_carries_no_roles_or_personal_data() -> None:
    token, _, _ = _issue(organisation_id=uuid.uuid4())
    payload = jwt.decode(token, options={"verify_signature": False})
    assert set(payload) == {"sub", "org", "tv", "iat", "exp", "jti"}


def test_super_admin_token_has_no_organisation() -> None:
    token, _, _ = _issue(organisation_id=None)
    assert "org" not in jwt.decode(token, options={"verify_signature": False})
    assert decode_access_token(token, secret=SECRET).organisation_id is None


def test_token_is_accepted_until_it_expires() -> None:
    # Issued long enough ago that a minute of TTL remains.
    token, _, _ = _issue(now=datetime.now(UTC) - TTL + timedelta(minutes=1))
    decode_access_token(token, secret=SECRET)


def test_expired_token_is_rejected() -> None:
    # No leeway: one minute past expiry is rejected.
    token, _, _ = _issue(now=datetime.now(UTC) - TTL - timedelta(minutes=1))
    with pytest.raises(Unauthenticated):
        decode_access_token(token, secret=SECRET)


def test_token_signed_with_another_secret_is_rejected() -> None:
    token, _, _ = _issue(secret=OTHER_SECRET)
    with pytest.raises(Unauthenticated):
        decode_access_token(token, secret=SECRET)


def test_tampered_token_is_rejected() -> None:
    token, _, _ = _issue()
    header, payload, signature = token.split(".")
    claims = json.loads(base64.urlsafe_b64decode(payload + "=="))
    claims["tv"] = 99
    forged = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=").decode()
    with pytest.raises(Unauthenticated):
        decode_access_token(f"{header}.{forged}.{signature}", secret=SECRET)


def _unsigned(payload: dict[str, object]) -> str:
    def part(value: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(value).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'none', 'typ': 'JWT'})}.{part(payload)}."


def test_unsigned_token_is_rejected() -> None:
    exp = int((datetime.now(UTC) + TTL).timestamp())
    payload: dict[str, object] = {
        "sub": str(uuid.uuid4()),
        "tv": 1,
        "iat": exp - 900,
        "exp": exp,
        "jti": "x",
    }
    with pytest.raises(Unauthenticated):
        decode_access_token(_unsigned(payload), secret=SECRET)


def _signed(payload: dict[str, object], algorithm: str = "HS256", secret: str = SECRET) -> str:
    return jwt.encode(payload, secret, algorithm=algorithm)


def _valid_payload() -> dict[str, object]:
    now = datetime.now(UTC)
    return {
        "sub": str(uuid.uuid4()),
        "org": str(uuid.uuid4()),
        "tv": 1,
        "iat": int(now.timestamp()),
        "exp": int((now + TTL).timestamp()),
        "jti": "abc",
    }


def test_other_hmac_algorithm_is_rejected() -> None:
    long_secret = SECRET * 2  # HS512 wants a 64-byte key
    with pytest.raises(Unauthenticated):
        decode_access_token(_signed(_valid_payload(), "HS512", long_secret), secret=long_secret)


@pytest.mark.parametrize("claim", ["sub", "tv", "iat", "exp", "jti"])
def test_token_missing_a_claim_is_rejected(claim: str) -> None:
    payload = _valid_payload()
    del payload[claim]
    with pytest.raises(Unauthenticated):
        decode_access_token(_signed(payload), secret=SECRET)


@pytest.mark.parametrize(
    ("claim", "value"),
    [("sub", "not-a-uuid"), ("org", "not-a-uuid"), ("tv", "1"), ("tv", 0), ("tv", True)],
)
def test_token_with_malformed_claim_is_rejected(claim: str, value: object) -> None:
    payload = _valid_payload()
    payload[claim] = value
    with pytest.raises(Unauthenticated):
        decode_access_token(_signed(payload), secret=SECRET)


def test_garbage_token_is_rejected() -> None:
    with pytest.raises(Unauthenticated):
        decode_access_token("not.a.token", secret=SECRET)


# --- Opaque tokens ---------------------------------------------------------------


def test_opaque_tokens_are_random_and_256_bit() -> None:
    first, second = new_opaque_token(), new_opaque_token()
    assert first != second
    assert len(base64.urlsafe_b64decode(first + "=")) == 32


def test_opaque_token_hash_is_sha256_and_stable() -> None:
    token = new_opaque_token()
    assert hash_opaque_token(token) == hash_opaque_token(token)
    assert len(hash_opaque_token(token)) == 32
    assert hash_opaque_token(token) != hash_opaque_token(new_opaque_token())
