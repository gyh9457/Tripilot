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


DEFAULT_TITLE = "新对话"
TITLE_MAX_LENGTH = 30


def derive_title(content: str | None) -> str:
    """design D6：由首条用户消息内容派生会话标题；无消息回退「新对话」，超长截断。"""
    if not content:
        return DEFAULT_TITLE
    if len(content) > TITLE_MAX_LENGTH:
        return content[:TITLE_MAX_LENGTH] + "…"
    return content


@dataclass
class Conversation:
    user_id: UUID
    id: UUID = field(default_factory=uuid4)
    created_at: datetime = field(default_factory=_utc_now)
    updated_at: datetime = field(default_factory=_utc_now)
    # 标题覆盖（conversation-item-actions）：用户显式重命名后非空，优先于首条消息派生；
    # 为 None 时列表/摘要回退到 derive_title 派生（design D6）。
    title: str | None = None
    # 会话侧不持有行程反向引用（design D1：外键仅挂在 Trip.conversation_id 单侧）；
    # 需查「某会话的行程」时由 TripRepository 按 conversation_id 查询。


@dataclass(frozen=True)
class ConversationListItem:
    """会话列表项：会话本体 + 列表展示所需的派生数据。

    取代此前层层扩容的位置元组（content → +trip_id → +trip_status）：
    新增派生字段只需加属性并按名访问，不会因位置变化在调用方静默错位。
    """

    conversation: Conversation
    first_message_content: str | None  # 首条用户消息内容；空会话为 None
    trip_id: UUID | None = None  # 关联行程 id；未关联为 None
    trip_status: str | None = None  # 关联行程状态（PLANNING / GENERATED）；未关联为 None

    @property
    def has_user_message(self) -> bool:
        return self.first_message_content is not None

    @property
    def title(self) -> str:
        # 覆盖优先：用户显式重命名优先于首条消息派生（conversation-item-actions）。
        return self.conversation.title or derive_title(self.first_message_content)
