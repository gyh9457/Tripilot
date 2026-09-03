from abc import ABC, abstractmethod
from uuid import UUID

from src.domain.entities.conversation import Conversation, Message


class ConversationRepository(ABC):
    @abstractmethod
    async def create(self, conversation: Conversation) -> Conversation: ...

    @abstractmethod
    async def list_by_user(
        self, user_id: UUID
    ) -> list[tuple[Conversation, str | None]]:
        """返回会话及其首条用户消息内容（无用户消息时为 None），按最近活动排序。"""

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
