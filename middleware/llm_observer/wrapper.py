"""LiteLLM wrapper that captures inference metadata.

Public API:
    async for chunk in observed_completion(messages=..., model=..., ...):
        ...

Yields content chunks (strings). After the stream ends, metadata has been
recorded to Prometheus and shipped to Redis.
"""
from __future__ import annotations

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import AsyncIterator, Optional

import litellm

from .metrics import ERRORS, LATENCY, REQUESTS, TOKENS, TTFT
from .shipper import ship

log = logging.getLogger(__name__)

# Keys we forward into metadata.gen_params (if the caller passed them).
_GEN_PARAM_KEYS = (
    "temperature", "max_tokens", "top_p",
    "presence_penalty", "frequency_penalty",
    "reasoning_effort", "stop",
)


def _provider_of(model: str) -> str:
    return model.split("/", 1)[0] if "/" in model else "openai"


def _safe_cost(model: str, prompt_tokens: int | None, completion_tokens: int | None) -> float | None:
    """Use LiteLLM's built-in pricing table. None if model/tokens unknown."""
    if not prompt_tokens and not completion_tokens:
        return None
    try:
        prompt_cost, completion_cost = litellm.cost_per_token(
            model=model,
            prompt_tokens=prompt_tokens or 0,
            completion_tokens=completion_tokens or 0,
        )
        return round(prompt_cost + completion_cost, 8)
    except Exception as e:
        log.debug("cost_per_token failed for %s: %s", model, e)
        return None


async def observed_completion(
    *,
    messages: list[dict],
    model: str,
    conversation_id: Optional[str] = None,
    user_id: Optional[str] = None,
    message_id: Optional[str] = None,
    **litellm_kwargs,
) -> AsyncIterator[str]:
    msg_id = message_id or str(uuid.uuid4())
    provider = _provider_of(model)
    started_at = datetime.now(timezone.utc)
    t0 = time.perf_counter()
    ttft: Optional[float] = None

    status = "success"
    error_type: Optional[str] = None
    error_message: Optional[str] = None
    prompt_tokens = completion_tokens = total_tokens = None
    accumulated: list[str] = []

    finish_reason: Optional[str] = None
    provider_request_id: Optional[str] = None

    gen_params = {k: litellm_kwargs[k] for k in _GEN_PARAM_KEYS if k in litellm_kwargs}

    try:
        response = await litellm.acompletion(
            model=model,
            messages=messages,
            stream=True,
            stream_options={"include_usage": True},
            **litellm_kwargs,
        )
        async for chunk in response:
            # Track first request id we see (some providers attach to every chunk).
            if provider_request_id is None:
                rid = getattr(chunk, "id", None)
                if rid:
                    provider_request_id = str(rid)

            if chunk.choices:
                delta = chunk.choices[0].delta.content or ""
                fr = getattr(chunk.choices[0], "finish_reason", None)
                if fr:
                    finish_reason = fr
                if delta:
                    if ttft is None:
                        ttft = time.perf_counter() - t0
                        TTFT.labels(model=model, provider=provider).observe(ttft)
                    accumulated.append(delta)
                    yield delta

            usage = getattr(chunk, "usage", None)
            if usage:
                prompt_tokens = getattr(usage, "prompt_tokens", None)
                completion_tokens = getattr(usage, "completion_tokens", None)
                total_tokens = getattr(usage, "total_tokens", None)

    except Exception as e:
        status = "error"
        error_type = type(e).__name__
        error_message = str(e)[:500]
        ERRORS.labels(provider=provider, error_type=error_type).inc()
        raise
    finally:
        elapsed = time.perf_counter() - t0
        LATENCY.labels(model=model, provider=provider, status=status).observe(elapsed)
        REQUESTS.labels(model=model, provider=provider, status=status).inc()
        if prompt_tokens:
            TOKENS.labels(model=model, provider=provider, kind="prompt").inc(prompt_tokens)
        if completion_tokens:
            TOKENS.labels(model=model, provider=provider, kind="completion").inc(completion_tokens)

        output_text = "".join(accumulated)
        input_chars = sum(len(m.get("content", "") or "") for m in messages)

        metadata = {
            "stream": True,
            "gen_params": gen_params or None,
            "finish_reason": finish_reason,
            "provider_request_id": provider_request_id,
            "input_chars": input_chars,
            "output_chars": len(output_text),
            "cost_usd": _safe_cost(model, prompt_tokens, completion_tokens),
        }
        # Drop None entries to keep JSONB small.
        metadata = {k: v for k, v in metadata.items() if v is not None}

        await ship({
            "message_id": msg_id,
            "conversation_id": conversation_id,
            "user_id": user_id,
            "model": model,
            "provider": provider,
            "status": status,
            "error_type": error_type,
            "error_message": error_message,
            "latency_ms": int(elapsed * 1000),
            "ttft_ms": int(ttft * 1000) if ttft else None,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": total_tokens,
            "request_started_at": started_at.isoformat(),
            "metadata": metadata,
        })
