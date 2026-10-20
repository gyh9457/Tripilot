from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.domain.entities.conversation import (
    TITLE_MAX_LENGTH,
    Conversation,
    Message,
    MessageRole,
)
from src.presentation.schemas.trips import ParsedRequirementOut, TripOut


class ConversationCreate(BaseModel):
    trip_id: UUID | None = None  # 可选：创建会话时即关联一个自有行程（1:1，design D3）
    client_conversation_id: UUID | None = None

    @model_validator(mode="after")
    def validate_creation_id(self) -> "ConversationCreate":
        if self.trip_id is not None and self.client_conversation_id is not None:
            raise ValueError("client_conversation_id cannot be used with trip_id")
        return self


class ConversationSummary(BaseModel):
    id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    title: str  # 由应用层派生（首条用户消息截断，无消息回退「新对话」）
    has_user_message: bool
    trip_id: UUID | None = None  # 关联行程标识；未关联为 None
    # 关联行程状态（TripStatus 值字符串：PLANNING / GENERATED），未关联为 None。
    # 侧边栏「已生成行程」标记以此判定，仅 GENERATED 才标记（PLANNING 尚在生成中）。
    trip_status: str | None = None

    @classmethod
    def from_domain(
        cls,
        conv: Conversation,
        title: str,
        trip_id: UUID | None = None,
        trip_status: str | None = None,
        has_user_message: bool = False,
    ) -> "ConversationSummary":
        return cls(
            id=conv.id,
            user_id=conv.user_id,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            title=title,
            has_user_message=has_user_message,
            trip_id=trip_id,
            trip_status=trip_status,
        )


class ConversationRename(BaseModel):
    # 标题覆盖（conversation-item-actions）：去空白、非空、≤30（与派生截断上限一致，design D4）。
    title: str = Field(min_length=1, max_length=TITLE_MAX_LENGTH)

    @field_validator("title")
    @classmethod
    def _strip_title(cls, v: str) -> str:
        stripped = v.strip()
        if not stripped:
            raise ValueError("title must not be blank")
        return stripped


class MessageCreate(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=4000)


class MessageOut(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime
    type: str | None = None

    @classmethod
    def from_domain(cls, message) -> "MessageOut":
        return cls(
            id=message.id,
            role=message.role.value,
            content=message.content,
            created_at=message.created_at,
            # Public conversation contract uses enum names (e.g. GENERATION_FAILED);
            # persistence keeps the lowercase enum value.
            type=message.type.name if message.type else None,
        )


class TurnRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message_id: UUID
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("text")
    @classmethod
    def _nonblank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("text must not be blank")
        return value


class TurnResponse(BaseModel):
    parsed: ParsedRequirementOut
    user_message: MessageOut
    assistant_message: MessageOut
    trip: TripOut | None = None
    revision: dict | None = None


class ConversationDetail(BaseModel):
    active_operation_id: UUID | None = None
    id: UUID
    user_id: UUID
    created_at: datetime
    updated_at: datetime
    messages: list[MessageOut] = Field(default_factory=list)
    trip_id: UUID | None = None  # design D1：关联行程标识，未关联为 None

    @classmethod
    def from_domain(cls, conv, messages, trip_id: UUID | None = None) -> "ConversationDetail":
        return cls(
            id=conv.id,
            user_id=conv.user_id,
            created_at=conv.created_at,
            updated_at=conv.updated_at,
            messages=[MessageOut.from_domain(m) for m in messages],
            trip_id=trip_id,
        )
