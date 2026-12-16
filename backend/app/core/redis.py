"""Redis client (ARCHITECTURE §2.3). Holds IDs and counters only, never personal data."""

from redis.asyncio import Redis

from app.core.config import Settings


def create_redis(settings: Settings) -> Redis:
    return Redis.from_url(str(settings.redis_url), socket_timeout=2, socket_connect_timeout=2)
