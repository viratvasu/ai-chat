"""Worker: consume Redis stream → write inference_logs to Postgres.

Pattern:
  - Consumer group "ingest" on stream "inference_logs"
  - One worker instance = one consumer (named by hostname)
  - XREADGROUP > → batch of pending entries
  - Process each → INSERT into inference_logs (idempotent on message_id)
  - XACK on success, leave un-acked on failure (Redis redelivers)
"""
from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import uuid

import redis.asyncio as redis

from .processor import init_db, process_event, close_db

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)-7s %(name)s · %(message)s",
)
log = logging.getLogger("worker")

REDIS_URL = f"redis://{os.getenv('REDIS_HOST', 'redis')}:{os.getenv('REDIS_PORT', '6379')}"
STREAM = os.getenv("REDIS_STREAM", "inference_logs")
GROUP = "ingest"
CONSUMER = f"worker-{socket.gethostname()}-{uuid.uuid4().hex[:6]}"
BATCH_SIZE = int(os.getenv("WORKER_BATCH_SIZE", "32"))
BLOCK_MS = int(os.getenv("WORKER_BLOCK_MS", "5000"))

shutdown = asyncio.Event()


async def ensure_group(r: redis.Redis) -> None:
    """Create the consumer group if it doesn't exist. Safe to call repeatedly."""
    try:
        await r.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
        log.info("created consumer group %s on stream %s", GROUP, STREAM)
    except redis.ResponseError as e:
        if "BUSYGROUP" in str(e):
            log.info("consumer group %s already exists", GROUP)
        else:
            raise


async def consume_loop(r: redis.Redis) -> None:
    log.info("worker %s starting; stream=%s group=%s", CONSUMER, STREAM, GROUP)

    # First, drain any entries that were delivered to this consumer but not acked
    # (could happen if this consumer name was used before — rare in practice).
    pending = await r.xreadgroup(
        GROUP, CONSUMER, {STREAM: "0"}, count=BATCH_SIZE, block=0
    )
    if pending:
        await handle_batch(r, pending)

    while not shutdown.is_set():
        try:
            resp = await r.xreadgroup(
                GROUP, CONSUMER, {STREAM: ">"}, count=BATCH_SIZE, block=BLOCK_MS
            )
            if not resp:
                continue  # block timeout, just loop
            await handle_batch(r, resp)
        except asyncio.CancelledError:
            break
        except Exception:
            log.exception("consume loop error; backing off")
            await asyncio.sleep(2)


async def handle_batch(r: redis.Redis, resp) -> None:
    """resp = [(stream_name, [(id, {fields}), ...])]"""
    for _stream, entries in resp:
        for entry_id, fields in entries:
            try:
                await process_event(fields)
                await r.xack(STREAM, GROUP, entry_id)
            except Exception:
                log.exception("failed to process %s; leaving un-acked for redelivery", entry_id)
                # Don't ack → Redis redelivers after pending timeout.


def _install_signal_handlers(loop: asyncio.AbstractEventLoop) -> None:
    def _signal(*_):
        log.info("shutdown signal received")
        shutdown.set()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal)


async def main() -> None:
    loop = asyncio.get_running_loop()
    _install_signal_handlers(loop)

    await init_db()
    r = redis.from_url(REDIS_URL, decode_responses=True)
    await ensure_group(r)

    try:
        await consume_loop(r)
    finally:
        log.info("worker stopping")
        await r.aclose()
        await close_db()


if __name__ == "__main__":
    asyncio.run(main())
