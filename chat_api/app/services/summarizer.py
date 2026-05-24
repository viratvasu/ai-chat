"""Rolling-summary context management.

When a conversation's raw history grows large, we:
  1. Take all messages older than the most recent KEEP_RECENT turns
  2. Send them (plus existing summary, if any) to a cheap model
  3. Get back a concise factual summary
  4. Persist on the conversation row (summary, summary_until_id)
  5. From then on, history sent to the LLM is:
        [system: previous summary]
        [recent N messages]

Trigger: total tokens in raw history exceeds TOKEN_TRIGGER, or message
count exceeds MSG_TRIGGER. Both checked cheaply on each turn.
"""
from __future__ import annotations

import logging
import os
from typing import Any

import litellm

log = logging.getLogger(__name__)

SUMMARY_MODEL = os.getenv("SUMMARY_MODEL", "groq/llama-3.1-8b-instant")
TOKEN_TRIGGER = int(os.getenv("SUMMARY_TOKEN_TRIGGER", "3000"))
MSG_TRIGGER = int(os.getenv("SUMMARY_MSG_TRIGGER", "20"))
KEEP_RECENT = int(os.getenv("SUMMARY_KEEP_RECENT", "10"))

_SYSTEM = (
    "You are a conversation summarizer. Produce a concise factual summary "
    "(2-4 short paragraphs, max 250 words) of the conversation below. "
    "Preserve: user goals, key facts, decisions, identifiers, numbers, names. "
    "Drop: greetings, filler, repeated information. Write in third person."
)


def _count_tokens(model: str, messages: list[dict]) -> int:
    try:
        return litellm.token_counter(model=model, messages=messages)
    except Exception:
        # Fallback: ~4 chars/token estimate.
        return sum(len(m.get("content") or "") for m in messages) // 4


def should_summarize(model: str, messages: list[dict]) -> bool:
    if len(messages) <= KEEP_RECENT + 2:
        return False
    if len(messages) >= MSG_TRIGGER:
        return True
    return _count_tokens(model, messages) >= TOKEN_TRIGGER


async def summarize(prior_summary: str | None, older_messages: list[dict]) -> str | None:
    """Call the cheap model to produce a new summary. Returns None on failure."""
    if not older_messages:
        return prior_summary

    chat: list[dict[str, Any]] = [{"role": "system", "content": _SYSTEM}]
    if prior_summary:
        chat.append({"role": "user", "content": f"Existing summary so far:\n{prior_summary}"})
    chat.append({
        "role": "user",
        "content": "Conversation messages to incorporate:\n\n" + _format_messages(older_messages),
    })

    try:
        resp = await litellm.acompletion(
            model=SUMMARY_MODEL,
            messages=chat,
            temperature=0.2,
            max_tokens=400,
            stream=False,
        )
        return (resp.choices[0].message.content or "").strip() or None
    except Exception as e:
        log.warning("summarization failed: %s", e)
        return None


def _format_messages(msgs: list[dict]) -> str:
    out = []
    for m in msgs:
        role = m.get("role", "user").upper()
        content = (m.get("content") or "").strip()
        out.append(f"[{role}]\n{content}")
    return "\n\n".join(out)
