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
    async def delete_messages_by_type(
        self, conversation_id: UUID, message_type: MessageType
    ) -> None:
        """删除某会话下指定 type 的全部消息；用于重跑前清除旧失败消息（conversation-native-ui D1）。"""
