from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.conversation import (
    Conversation,
    ConversationListItem,
    Message,
    MessageType,
)


class ConversationRepository(ABC):
    @abstractmethod
    async def create(self, conversation: Conversation) -> Conversation: ...

    @abstractmethod
    async def create_once(self, conversation: Conversation) -> Conversation | None:
        """按指定会话 ID 幂等创建；ID 属于其他用户时返回 None。"""

    @abstractmethod
    async def list_by_user(self, user_id: UUID) -> list[ConversationListItem]:
        """返回会话列表项（会话本体 + 首条用户消息内容 + 关联行程 id 与状态），按最近活动排序。"""

    @abstractmethod
    async def get_with_messages(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None] | None:
        """返回会话、按时间升序的消息、关联行程 id（未关联为 None）；非所有者或不存在返回 None（映射 404）。"""

    @abstractmethod
    async def append_message(
        self, conversation_id: UUID, user_id: UUID, message: Message
    ) -> Message | None:
        """追加消息并持久化；非所有者或会话不存在返回 None（映射 404）。"""

    @abstractmethod
    async def append_message_once(
        self, conversation_id: UUID, user_id: UUID, message: Message
    ) -> Message | None:
        """按消息 ID 幂等追加；实现必须保证并发插入的原子性。"""

    @abstractmethod
    async def get_by_id(self, conversation_id: UUID, user_id: UUID) -> "Conversation | None":
        """按 id 与归属用户取会话（软删会话视为不存在）；供重命名前校验。"""

    @abstractmethod
    async def update(self, conversation: "Conversation") -> None:
        """定向持久化会话变更（当前仅 title 覆盖）；不写 updated_at。"""

    @abstractmethod
    async def soft_delete(self, conversation_id: UUID, user_id: UUID) -> bool:
        """软删会话（置 deleted_at）；仅对归属用户且未软删者生效，返回是否实际删除。"""

    @abstractmethod
    async def delete_messages_by_type(
        self, conversation_id: UUID, message_type: MessageType
    ) -> None:
        """删除某会话下指定 type 的全部消息；用于重跑前清除旧失败消息（conversation-native-ui D1）。"""
