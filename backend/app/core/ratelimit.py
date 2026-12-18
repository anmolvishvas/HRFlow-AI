"""Rate limits and login lockout in Redis (API §8, §13; PRD FR-AUTH-08, NFR-SEC-07).

- Fixed windows: one counter per rule and subject, created with its expiry in
  the same Redis transaction, so a counter can never outlive its window.
- Exceeding a limit raises `RateLimited` (429 with `Retry-After`).
- Subjects are hashed before they become Redis keys, so keys hold no raw email
  addresses or IP addresses (API §3, "IDs and counters only").
- If Redis is unavailable, auth limits fail closed (503) and other limits fail
  open with a logged warning (API §13).

The values are the API §8 starting points (API-05), held here rather than in the
environment. Limits for AI, uploads and exports are added with those modules.
"""

import hashlib
from dataclasses import dataclass

import structlog
from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.errors import RateLimited, ServiceUnavailable

_log = structlog.get_logger("ratelimit")


@dataclass(frozen=True, slots=True)
class Rule:
    name: str
    limit: int
    window_s: int
    # Auth limits protect credentials, so they must not be skipped when Redis fails.
    fail_closed: bool


LOGIN_PER_IP = Rule("login-ip", limit=20, window_s=60, fail_closed=True)
RECOVERY_PER_IP = Rule("recovery-ip", limit=5, window_s=15 * 60, fail_closed=True)
RECOVERY_PER_EMAIL = Rule("recovery-email", limit=3, window_s=60 * 60, fail_closed=True)
REFRESH_PER_USER = Rule("refresh-user", limit=30, window_s=60, fail_closed=True)
DEFAULT_PER_USER = Rule("user", limit=300, window_s=60, fail_closed=False)
# API §8 "Sensitive reveal"; not an auth endpoint, so it fails open (API §13).
REVEAL_PER_USER = Rule("reveal-user", limit=30, window_s=60 * 60, fail_closed=False)

# FR-AUTH-08: 5 failed logins for one email within 15 minutes lock it for 15 minutes.
LOGIN_FAILURES_PER_EMAIL = Rule("login-failures", limit=5, window_s=15 * 60, fail_closed=True)
LOCKOUT_S = 15 * 60


def subject_key(value: str) -> str:
    """A stable, non-reversible-at-a-glance key part for an email, IP or ID."""
    return hashlib.sha256(value.strip().lower().encode("utf-8")).hexdigest()[:32]


def client_ip(request: Request) -> str:
    # Behind the reverse proxy, uvicorn's proxy-headers setting fills request.client.
    return request.client.host if request.client else "unknown"


def _counter_key(rule: Rule, subject: str) -> str:
    return f"rl:{rule.name}:{subject_key(subject)}"


def _lock_key(email: str) -> str:
    return f"rl:login-lock:{subject_key(email)}"


def _unavailable(rule_name: str, fail_closed: bool) -> None:
    _log.warning("rate_limit_unavailable", rule=rule_name, fail_closed=fail_closed)
    if fail_closed:
        raise ServiceUnavailable


async def _count(redis: Redis, rule: Rule, subject: str) -> tuple[int, int]:
    """Add one to the rule's window for `subject`; return (count, seconds left)."""
    key = _counter_key(rule, subject)
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(key)
        pipe.expire(key, rule.window_s, nx=True)
        pipe.ttl(key)
        count, _, ttl = await pipe.execute()
    return int(count), int(ttl)


async def hit(redis: Redis, rule: Rule, subject: str) -> None:
    """Count one request against `rule` for `subject`; raise `RateLimited` past the limit."""
    try:
        count, ttl = await _count(redis, rule, subject)
    except RedisError:
        _unavailable(rule.name, rule.fail_closed)
        return
    if count > rule.limit:
        raise RateLimited(ttl)


async def check_login_lock(redis: Redis, email: str) -> None:
    """Raise `RateLimited` while `email` is locked out (FR-AUTH-08).

    Applies whether or not the email belongs to an account, so the response
    reveals nothing about which emails exist.
    """
    try:
        ttl = int(await redis.ttl(_lock_key(email)))
    except RedisError:
        _unavailable("login-lock", fail_closed=True)
        return
    if ttl > 0:
        raise RateLimited(ttl)


async def record_login_failure(redis: Redis, email: str) -> bool:
    """Count a failed login; lock the email once the limit is reached.

    Returns True when this failure started a lockout, so the caller can audit it.
    """
    try:
        count, _ = await _count(redis, LOGIN_FAILURES_PER_EMAIL, email)
        if count < LOGIN_FAILURES_PER_EMAIL.limit:
            return False
        async with redis.pipeline(transaction=True) as pipe:
            pipe.set(_lock_key(email), 1, ex=LOCKOUT_S)
            pipe.delete(_counter_key(LOGIN_FAILURES_PER_EMAIL, email))
            await pipe.execute()
    except RedisError:
        _unavailable("login-failures", fail_closed=True)
        return False
    return True


async def clear_login_failures(redis: Redis, email: str) -> None:
    """Forget earlier failures after a successful login."""
    try:
        await redis.delete(_counter_key(LOGIN_FAILURES_PER_EMAIL, email))
    except RedisError:
        _unavailable("login-failures", fail_closed=True)
