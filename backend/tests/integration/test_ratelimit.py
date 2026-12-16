"""Rate limits and login lockout against real Redis (API §8, §13; FR-AUTH-08)."""

import uuid
from collections.abc import AsyncIterator

import pytest
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.errors import RateLimited, ServiceUnavailable
from app.core.ratelimit import (
    LOCKOUT_S,
    LOGIN_FAILURES_PER_EMAIL,
    Rule,
    check_login_lock,
    clear_login_failures,
    hit,
    record_login_failure,
    subject_key,
)

pytestmark = pytest.mark.anyio

SMALL = Rule("test-small", limit=3, window_s=60, fail_closed=True)
OPEN = Rule("test-open", limit=3, window_s=60, fail_closed=False)


@pytest.fixture
async def redis(settings: Settings) -> AsyncIterator[Redis]:
    client = Redis.from_url(str(settings.redis_url))
    yield client
    await client.aclose()


@pytest.fixture
async def broken_redis() -> AsyncIterator[Redis]:
    client = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=1)
    yield client
    await client.aclose()


def email() -> str:
    # A fresh synthetic address per test, so tests never share counters.
    return f"person-{uuid.uuid4().hex[:10]}@example.test"


async def test_limit_allows_up_to_the_limit_then_rejects(redis: Redis) -> None:
    subject = str(uuid.uuid4())
    for _ in range(SMALL.limit):
        await hit(redis, SMALL, subject)
    with pytest.raises(RateLimited) as caught:
        await hit(redis, SMALL, subject)
    assert 0 < caught.value.retry_after_s <= SMALL.window_s
    assert caught.value.headers == {"Retry-After": str(caught.value.retry_after_s)}


async def test_counters_always_expire_and_hold_no_raw_subject(redis: Redis) -> None:
    address = email()
    await hit(redis, SMALL, address)
    assert 0 < await redis.ttl(f"rl:test-small:{subject_key(address)}") <= SMALL.window_s
    async for key in redis.scan_iter(match="rl:*"):
        assert address.encode() not in key


async def test_subjects_and_rules_are_counted_separately(redis: Redis) -> None:
    first, second = str(uuid.uuid4()), str(uuid.uuid4())
    for _ in range(SMALL.limit):
        await hit(redis, SMALL, first)
    await hit(redis, SMALL, second)
    await hit(redis, OPEN, first)


async def test_email_subjects_ignore_case_and_spaces(redis: Redis) -> None:
    address = email()
    for variant in (address, address.upper(), f"  {address} "):
        await hit(redis, SMALL, variant)
    with pytest.raises(RateLimited):
        await hit(redis, SMALL, address)


async def test_fifth_failure_locks_the_email_for_15_minutes(redis: Redis) -> None:
    address = email()
    for _ in range(LOGIN_FAILURES_PER_EMAIL.limit - 1):
        assert await record_login_failure(redis, address) is False
        await check_login_lock(redis, address)
    assert await record_login_failure(redis, address) is True
    with pytest.raises(RateLimited) as caught:
        await check_login_lock(redis, address)
    assert LOCKOUT_S - 5 <= caught.value.retry_after_s <= LOCKOUT_S


async def test_lockout_is_per_email(redis: Redis) -> None:
    locked, other = email(), email()
    for _ in range(LOGIN_FAILURES_PER_EMAIL.limit):
        await record_login_failure(redis, locked)
    await check_login_lock(redis, other)


async def test_successful_login_clears_earlier_failures(redis: Redis) -> None:
    address = email()
    for _ in range(LOGIN_FAILURES_PER_EMAIL.limit - 1):
        await record_login_failure(redis, address)
    await clear_login_failures(redis, address)
    for _ in range(LOGIN_FAILURES_PER_EMAIL.limit - 1):
        assert await record_login_failure(redis, address) is False
    await check_login_lock(redis, address)


async def test_auth_limits_fail_closed_without_redis(broken_redis: Redis) -> None:
    address = email()
    with pytest.raises(ServiceUnavailable):
        await hit(broken_redis, SMALL, address)
    with pytest.raises(ServiceUnavailable):
        await check_login_lock(broken_redis, address)
    with pytest.raises(ServiceUnavailable):
        await record_login_failure(broken_redis, address)
    with pytest.raises(ServiceUnavailable):
        await clear_login_failures(broken_redis, address)


async def test_other_limits_fail_open_without_redis(broken_redis: Redis) -> None:
    await hit(broken_redis, OPEN, str(uuid.uuid4()))
