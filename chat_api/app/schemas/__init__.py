import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class ConversationCreate(BaseModel):
    title: Optional[str] = None


class ConversationPatch(BaseModel):
    is_active: Optional[bool] = None
    title: Optional[str] = None


class ConversationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: str
    title: Optional[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class ConversationListItem(ConversationOut):
    message_count: int = 0


class ConversationList(BaseModel):
    items: list[ConversationListItem]
    total: int


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    role: Literal["user", "assistant", "system"]
    content: str
    status: Literal["complete", "cancelled"]
    created_at: datetime


class ConversationDetail(ConversationOut):
    messages: list[MessageOut] = []


class SendMessageIn(BaseModel):
    content: str = Field(min_length=1, max_length=20000)
    model: Optional[str] = None
    temperature: Optional[float] = Field(default=None, ge=0, le=2)
    max_tokens: Optional[int] = Field(default=None, ge=1, le=32000)
    top_p: Optional[float] = Field(default=None, ge=0, le=1)
    system_prompt: Optional[str] = Field(default=None, max_length=8000)
    reasoning_effort: Optional[Literal["low", "medium", "high"]] = None
