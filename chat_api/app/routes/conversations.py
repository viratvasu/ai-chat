import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..db.models import Conversation, Message
from ..db.session import get_db
from ..deps import get_user_id
from ..schemas import (
    ConversationCreate,
    ConversationDetail,
    ConversationList,
    ConversationListItem,
    ConversationOut,
    ConversationPatch,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


async def _get_owned(db: AsyncSession, conv_id: uuid.UUID, user_id: str) -> Conversation:
    conv = await db.get(Conversation, conv_id)
    if not conv or conv.user_id != user_id:
        raise HTTPException(status_code=404, detail="conversation not found")
    return conv


@router.post("", response_model=ConversationOut, status_code=status.HTTP_201_CREATED)
async def create_conversation(
    body: ConversationCreate,
    user_id: str = Depends(get_user_id),
    db: AsyncSession = Depends(get_db),
):
    conv = Conversation(user_id=user_id, title=body.title)
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return conv


@router.get("", response_model=ConversationList)
async def list_conversations(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    active_only: bool = True,
    user_id: str = Depends(get_user_id),
    db: AsyncSession = Depends(get_db),
):
    msg_count = func.count(Message.id).label("message_count")
    stmt = (
        select(Conversation, msg_count)
        .outerjoin(Message, Message.conversation_id == Conversation.id)
        .where(Conversation.user_id == user_id)
        .group_by(Conversation.id)
        .order_by(Conversation.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if active_only:
        stmt = stmt.where(Conversation.is_active.is_(True))

    rows = (await db.execute(stmt)).all()

    total_stmt = select(func.count(Conversation.id)).where(Conversation.user_id == user_id)
    if active_only:
        total_stmt = total_stmt.where(Conversation.is_active.is_(True))
    total = (await db.execute(total_stmt)).scalar_one()

    items = [
        ConversationListItem(
            id=c.id,
            user_id=c.user_id,
            title=c.title,
            is_active=c.is_active,
            created_at=c.created_at,
            updated_at=c.updated_at,
            message_count=mc or 0,
        )
        for c, mc in rows
    ]
    return ConversationList(items=items, total=total)


@router.get("/{conv_id}", response_model=ConversationDetail)
async def get_conversation(
    conv_id: uuid.UUID,
    user_id: str = Depends(get_user_id),
    db: AsyncSession = Depends(get_db),
):
    stmt = (
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conv_id)
    )
    conv = (await db.execute(stmt)).scalar_one_or_none()
    if not conv or conv.user_id != user_id:
        raise HTTPException(status_code=404, detail="conversation not found")
    return conv


@router.patch("/{conv_id}", response_model=ConversationOut)
async def patch_conversation(
    conv_id: uuid.UUID,
    body: ConversationPatch,
    user_id: str = Depends(get_user_id),
    db: AsyncSession = Depends(get_db),
):
    conv = await _get_owned(db, conv_id, user_id)
    if body.is_active is not None:
        conv.is_active = body.is_active
    if body.title is not None:
        conv.title = body.title
    await db.commit()
    await db.refresh(conv)
    return conv
