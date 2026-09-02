from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from src.domain.entities.conversation import Conversation, Message, MessageRole


class ConversationCreate(BaseModel):
    trip_id: UUID | None = None  # 可选：创建会话时即关联一个自有行程（1:1，design D3）


class ConversationSummary(BaseModel):
    id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    # 注意：按 design D1，外键仅挂在 Trip.conversation_id 单侧，会话侧不存 trip_id，
    # 故摘要不含所属行程标识（spec 中「可含」为可选，v1 不查）。

    @classmethod
    def from_domain(cls, conv: Conversation) -> "ConversationSummary":
        return cls(
            id=conv.id,
            user_id=conv.user_id,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        )


class MessageCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime

    @classmethod
    def from_domain(cls, message) -> "MessageOut":
        return cls(
            id=message.id,
            role=message.role.value,
            content=message.content,
            created_at=message.created_at,
        )


class ConversationDetail(BaseModel):
    id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, conv, messages) -> "ConversationDetail":
        return cls(
            id=conv.id,
            user_id=conv.user_id,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=[MessageOut.from_domain(m) for m in messages],
        )
