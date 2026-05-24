"""Send-message + SSE streaming route."""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from llm_observer import observed_completion

from ..config import settings
from ..db.models import Conversation, Message
from ..db.session import SessionLocal, get_db
from ..deps import get_user_id
from ..schemas import SendMessageIn
from ..services.redaction import redact
from ..services.summarizer import KEEP_RECENT, should_summarize, summarize

router = APIRouter(prefix="/conversations", tags=["chat"])
log = logging.getLogger(__name__)


def _sse(event: str, data: dict) -> bytes:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()


async def _load_messages(db: AsyncSession, conv_id: uuid.UUID) -> list[Message]:
    stmt = (
        select(Message)
        .where(Message.conversation_id == conv_id)
        .order_by(Message.created_at)
    )
    return list((await db.execute(stmt)).scalars().all())


def _to_dict(m: Message) -> dict:
    return {"role": m.role, "content": m.content}


def _messages_after(messages: list[Message], cutoff_id: uuid.UUID | None) -> list[Message]:
    """Messages strictly after the one whose id == cutoff_id. If no cutoff, all messages."""
    if cutoff_id is None:
        return messages
    out: list[Message] = []
    seen_cutoff = False
    for m in messages:
        if seen_cutoff:
            out.append(m)
        elif m.id == cutoff_id:
            seen_cutoff = True
    # If cutoff not found (e.g. message deleted), fall back to all to be safe.
    return out if seen_cutoff else messages


@router.post("/{conv_id}/messages")
async def send_message(
    conv_id: uuid.UUID,
    body: SendMessageIn,
    request: Request,
    user_id: str = Depends(get_user_id),
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conv_id)
    if not conv or conv.user_id != user_id:
        raise HTTPException(status_code=404, detail="conversation not found")
    if not conv.is_active:
        raise HTTPException(status_code=400, detail="conversation is archived")

    model = body.model or settings.default_model

    # Store raw user input in our DB (we control access). Redact only when
    # sending to the LLM provider.
    user_msg = Message(
        conversation_id=conv.id, role="user", content=body.content, status="complete"
    )
    db.add(user_msg)
    if not conv.title:
        conv.title = body.content[:60].strip() or "Untitled chat"
    await db.flush()
    all_messages = await _load_messages(db, conv.id)
    await db.commit()
    user_msg_id = str(user_msg.id)

    # Build the history that gets sent to the LLM.
    #   1. Start from messages NOT already covered by the existing summary
    #   2. If still too long, summarize older half now (and persist)
    #   3. Prepend the (possibly new) summary as a system message
    msgs_for_llm = _messages_after(all_messages, conv.summary_until_id)

    if should_summarize(model, [_to_dict(m) for m in msgs_for_llm]):
        older = msgs_for_llm[:-KEEP_RECENT] if len(msgs_for_llm) > KEEP_RECENT else []
        recent = msgs_for_llm[-KEEP_RECENT:]
        if older:
            new_summary = await summarize(
                conv.summary,
                [_to_dict(m) for m in older],
            )
            if new_summary:
                conv.summary = new_summary
                conv.summary_until_id = older[-1].id
                await db.commit()
                msgs_for_llm = recent

    history: list[dict] = []
    if conv.summary:
        history.append({"role": "system", "content": f"Earlier conversation summary:\n{conv.summary}"})
    history.extend(_to_dict(m) for m in msgs_for_llm)

    # Redact every message in the history before it leaves for the LLM.
    history = [{"role": m["role"], "content": redact(m["content"]) or ""} for m in history]

    # Prepend system prompt if provided.
    if body.system_prompt:
        history = [{"role": "system", "content": body.system_prompt}, *history]

    # Generation params — only include those that were set.
    gen_kwargs: dict = {}
    if body.temperature is not None: gen_kwargs["temperature"] = body.temperature
    if body.max_tokens is not None: gen_kwargs["max_tokens"] = body.max_tokens
    if body.top_p is not None: gen_kwargs["top_p"] = body.top_p
    if body.reasoning_effort is not None: gen_kwargs["reasoning_effort"] = body.reasoning_effort

    # Pre-allocate assistant message id (also used as inference_logs idempotency key).
    assistant_msg_id = uuid.uuid4()

    async def event_stream() -> AsyncIterator[bytes]:
        yield _sse("message_saved", {"id": user_msg_id})
        yield _sse(
            "assistant_start",
            {"id": str(assistant_msg_id), "model": model, "provider": model.split("/", 1)[0]},
        )

        accumulated: list[str] = []
        status = "complete"
        try:
            async for delta in observed_completion(
                messages=history,
                model=model,
                conversation_id=str(conv.id),
                user_id=user_id,
                message_id=str(assistant_msg_id),
                **gen_kwargs,
            ):
                if await request.is_disconnected():
                    status = "cancelled"
                    break
                accumulated.append(delta)
                yield _sse("token", {"delta": delta})

        except asyncio.CancelledError:
            status = "cancelled"
            raise
        except Exception as e:
            log.exception("LLM call failed")
            yield _sse("error", {"error_type": type(e).__name__, "message": str(e)[:500]})
            status = "error"
        finally:
            content = "".join(accumulated)
            # Skip persisting empty assistant turns (errors, immediate cancels).
            if content:
                try:
                    async with SessionLocal() as s:
                        s.add(
                            Message(
                                id=assistant_msg_id,
                                conversation_id=conv.id,
                                role="assistant",
                                content=content,
                                status="cancelled" if status == "cancelled" else "complete",
                            )
                        )
                        target = await s.get(Conversation, conv.id)
                        if target:
                            target.updated_at = target.updated_at  # noqa: triggers onupdate
                        await s.commit()
                except Exception:
                    log.exception("failed to persist assistant message")

            if status != "error":
                yield _sse(
                    "done",
                    {"id": str(assistant_msg_id), "status": status, "empty": not content},
                )

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )
