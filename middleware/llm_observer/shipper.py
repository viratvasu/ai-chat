"""Push inference events to Redis Stream (fire-and-forget)."""
import json
import logging
import os
import redis.asyncio as redis

log = logging.getLogger(__name__)

_REDIS_URL = f"redis://{os.getenv('REDIS_HOST', 'redis')}:{os.getenv('REDIS_PORT', '6379')}"
_STREAM = os.getenv("REDIS_STREAM", "inference_logs")

_client: redis.Redis | None = None


def _get_client() -> redis.Redis:
    global _client
    if _client is None:
        _client = redis.from_url(_REDIS_URL, decode_responses=True)
    return _client


async def ship(event: dict) -> None:
    """Push one event to the Redis stream. Never raises — logging must not break chat."""
    try:
        payload = {k: (json.dumps(v) if not isinstance(v, (str, int, float)) else v)
                   for k, v in event.items() if v is not None}
        await _get_client().xadd(_STREAM, payload)
    except Exception as e:
        log.warning("failed to ship inference event: %s", e)
