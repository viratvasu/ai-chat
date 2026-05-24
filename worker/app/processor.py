"""Parse a Redis event and insert it into inference_logs.

The shipper serializes:
  - str/int/float → passed as-is (string in Redis)
  - everything else (dicts, lists) → json.dumps
All Redis values come back as strings; we coerce per-column.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from typing import Any

import asyncpg

log = logging.getLogger(__name__)

_pool: asyncpg.Pool | None = None


def _dsn() -> str:
    return (
        f"postgresql://{os.getenv('POSTGRES_USER', 'aichat')}:"
        f"{os.getenv('POSTGRES_PASSWORD', 'aichat')}@"
        f"{os.getenv('POSTGRES_HOST', 'postgres')}:"
        f"{os.getenv('POSTGRES_PORT', '5432')}/"
        f"{os.getenv('POSTGRES_DB', 'aichat')}"
    )


async def init_db() -> None:
    global _pool
    _pool = await asyncpg.create_pool(_dsn(), min_size=1, max_size=4)
    log.info("db pool ready")


async def close_db() -> None:
    if _pool:
        await _pool.close()


def _as_int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _as_str(v: Any) -> str | None:
    if v is None or v == "":
        return None
    return str(v)


def _as_json(v: Any) -> dict:
    if not v:
        return {}
    if isinstance(v, dict):
        return v
    try:
        parsed = json.loads(v)
        return parsed if isinstance(parsed, dict) else {}
    except (TypeError, ValueError, json.JSONDecodeError):
        return {}


def _as_ts(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(v)
    except (TypeError, ValueError):
        return None


INSERT_SQL = """
INSERT INTO inference_logs (
    message_id, conversation_id, user_id,
    model, provider, status, error_type, error_message,
    latency_ms, ttft_ms,
    prompt_tokens, completion_tokens, total_tokens,
    metadata, request_started_at
) VALUES (
    $1, $2, $3,
    $4, $5, $6, $7, $8,
    $9, $10,
    $11, $12, $13,
    $14::jsonb, $15
)
ON CONFLICT (message_id) DO NOTHING
"""


async def process_event(fields: dict) -> None:
    """Insert one inference event. Idempotent on message_id.

    Also derives a small amount of metadata (e.g. output_truncated) before
    storing in the JSONB column.
    """
    message_id = _as_str(fields.get("message_id"))
    if not message_id:
        log.warning("event without message_id; skipping: %s", fields)
        return

    model = _as_str(fields.get("model")) or "unknown"
    provider = _as_str(fields.get("provider")) or "unknown"
    status = _as_str(fields.get("status")) or "unknown"

    metadata = _as_json(fields.get("metadata"))
    # Derived flag: was the response cut off by max_tokens?
    if metadata.get("finish_reason") == "length":
        metadata["output_truncated"] = True

    args = (
        message_id,
        _as_str(fields.get("conversation_id")),
        _as_str(fields.get("user_id")),
        model,
        provider,
        status,
        _as_str(fields.get("error_type")),
        _as_str(fields.get("error_message")),
        _as_int(fields.get("latency_ms")),
        _as_int(fields.get("ttft_ms")),
        _as_int(fields.get("prompt_tokens")),
        _as_int(fields.get("completion_tokens")),
        _as_int(fields.get("total_tokens")),
        json.dumps(metadata),
        _as_ts(fields.get("request_started_at")) or datetime.utcnow(),
    )

    async with _pool.acquire() as conn:
        await conn.execute(INSERT_SQL, *args)

    log.debug("inserted inference_log message_id=%s status=%s", message_id, status)
