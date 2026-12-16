"""Security primitives (ARCHITECTURE §7.1; FR-AUTH-01, FR-AUTH-02, FR-AUTH-04, FR-AUTH-05).

- Passwords: Argon2id hashes and the password policy.
- Access tokens: HS256 JWTs carrying only identity claims. Roles are never
  read from the token; permissions are resolved on the server.
- Opaque tokens (refresh, invite, reset): random 256-bit values, stored only
  as SHA-256 hashes.

Pure functions with no I/O; the clock is passed in where it matters.
"""

import hashlib
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from functools import cache
from importlib import resources

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.errors import Unauthenticated

# --- Passwords -----------------------------------------------------------------

MIN_PASSWORD_LENGTH = 10
# Bounds the hashing work an oversized input can cause.
MAX_PASSWORD_LENGTH = 128

# argon2-cffi's defaults are Argon2id with the RFC 9106 low-memory profile.
_hasher = PasswordHasher()


class PasswordIssue(StrEnum):
    """Stable codes for password policy failures (API §2.7 `errors[].code`)."""

    TOO_SHORT = "too_short"
    TOO_LONG = "too_long"
    TOO_COMMON = "too_common"


@cache
def _common_passwords() -> frozenset[str]:
    text = resources.files("app.core").joinpath("data/common_passwords.txt").read_text("utf-8")
    return frozenset(line for line in text.splitlines() if line and not line.startswith("#"))


def password_issue(password: str) -> PasswordIssue | None:
    """Return why `password` breaks the policy (FR-AUTH-01), or None if it is acceptable."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return PasswordIssue.TOO_SHORT
    if len(password) > MAX_PASSWORD_LENGTH:
        return PasswordIssue.TOO_LONG
    if password.lower() in _common_passwords():
        return PasswordIssue.TOO_COMMON
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    """Check a password against its stored hash; any malformed hash counts as a mismatch."""
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


def verify_against_dummy(password: str) -> None:
    """Spend the same hashing time as a real check, for unknown emails.

    Login calls this when no user matches, so response time does not reveal
    whether an account exists (FR-AUTH-05 spirit; API §5.1).
    """
    verify_password(_dummy_hash(), password)


# --- Access tokens ---------------------------------------------------------------

JWT_ALGORITHM = "HS256"
_REQUIRED_CLAIMS = ["sub", "tv", "iat", "exp", "jti"]


@dataclass(frozen=True, slots=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    # None for Super Admins, who belong to no organisation.
    organisation_id: uuid.UUID | None
    token_version: int
    issued_at: datetime
    expires_at: datetime
    token_id: str


def issue_access_token(
    *,
    secret: str,
    user_id: uuid.UUID,
    organisation_id: uuid.UUID | None,
    token_version: int,
    ttl: timedelta,
    now: datetime,
) -> str:
    """Sign an access token with the claims in ARCHITECTURE §7.1."""
    payload: dict[str, object] = {
        "sub": str(user_id),
        "tv": token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()),
        "jti": uuid.uuid4().hex,
    }
    if organisation_id is not None:
        payload["org"] = str(organisation_id)
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, *, secret: str) -> AccessTokenClaims:
    """Verify signature, algorithm and expiry, and parse the claims.

    Raises `Unauthenticated` for any invalid, expired or malformed token,
    without saying which check failed.
    """
    try:
        payload = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": _REQUIRED_CLAIMS},
        )
        org = payload.get("org")
        token_version = payload["tv"]
        # bool is a subclass of int; `"tv": true` must not pass as version 1.
        if type(token_version) is not int or token_version < 1:
            raise ValueError("invalid token version")
        return AccessTokenClaims(
            user_id=uuid.UUID(payload["sub"]),
            organisation_id=uuid.UUID(org) if org is not None else None,
            token_version=token_version,
            issued_at=datetime.fromtimestamp(payload["iat"], UTC),
            expires_at=datetime.fromtimestamp(payload["exp"], UTC),
            token_id=str(payload["jti"]),
        )
    except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
        raise Unauthenticated from exc


# --- Opaque tokens ---------------------------------------------------------------


def new_opaque_token() -> str:
    """A random 256-bit token, URL-safe. Only its hash is ever stored."""
    return secrets.token_urlsafe(32)


def hash_opaque_token(token: str) -> bytes:
    """SHA-256 of the token, as stored in `token_hash` columns (DATABASE §5.1)."""
    return hashlib.sha256(token.encode("utf-8")).digest()
