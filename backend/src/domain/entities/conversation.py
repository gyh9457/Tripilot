from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4


def _utc_now() -> datetime:
    # datetime.utcnow() 已弃用；保持 naive（与 DB 列一致），仅替换实现
    return datetime.now(timezone.utc).replace(tzinfo=None)


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class MessageType(str, Enum):
    # 会话消息上的语义类型。空类型 = 普通对话消息。
    # 当前已登记：GENERATION_FAILED（行程生成失败的对话式呈现）。
    # 新增语义类型须在 openspec/conversation-session 中 ADDED，本枚举禁止凭空扩展。
    GENERATION_FAILED = "generation_failed"


@dataclass
class Message:
    conversation_id: UUID
    id: UUID = field(default_factory=uuid4)
    role: MessageRole = MessageRole.USER
    content: str = ""
    created_at: datetime = field(default_factory=_utc_now)
    # 语义类型；普通对话消息为 None。生成失败等系统消息须显式标注（trip-generation 失败回流契约）。
    type: MessageType | None = None


@dataclass
class Conversation:
    user_id: UUID
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    # 会话侧不持有行程反向引用（design D1：外键仅挂在 Trip.conversation_id 单侧）；
    # 需查「某会话的行程」时由 TripRepository 按 conversation_id 查询。
