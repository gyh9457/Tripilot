from uuid import UUID

from src.domain.entities.conversation import (
    Conversation,
    ConversationListItem,
    Message,
    MessageRole,
)
from src.domain.exceptions import ConversationNotFoundError
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.trip_repository import TripRepository


class ConversationUseCases:
    def __init__(
        self,
        conversations: ConversationRepository,
        trips: TripRepository,
        operations=None,
    ) -> None:
        self.conversations = conversations
        self.trips = trips
        self.operations = operations

    async def create_conversation(
        self, user_id: UUID, trip_id: UUID | None = None,
        client_conversation_id: UUID | None = None,
    ) -> Conversation:
        if client_conversation_id is not None and trip_id is not None:
            raise ValueError("client_conversation_id cannot be used with trip_id")
        # 先确认关联 trip 存在且归属当前用户，再建会话；
        # 校验失败在「任何写操作之前」抛出，避免留下无关联行程的孤儿会话。
        trip = None
        if trip_id is not None:
            trip = await self.trips.get_by_id(trip_id, user_id)
            if trip is None:
                raise ConversationNotFoundError("trip not found or not owned")

        conv = Conversation(user_id=user_id, id=client_conversation_id) if client_conversation_id else Conversation(user_id=user_id)
        if client_conversation_id:
            saved = await self.conversations.create_once(conv)
            if saved is None:
                raise ConversationNotFoundError("conversation not found or not owned")
            conv = saved
        else:
            await self.conversations.create(conv)
        if trip is not None:
            trip.conversation_id = conv.id
            await self.trips.update(trip)
        return conv

    async def list_conversations(self, user_id: UUID) -> list[ConversationListItem]:
        # 标题派生在领域层（ConversationListItem.title），应用层不再拆装位置元组。
        return await self.conversations.list_by_user(user_id)

    async def get_conversation(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None]:
        result = await self.conversations.get_with_messages(conversation_id, user_id)
        if result is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        return result

    async def active_operation_id(self, conversation_id, user_id):
        return await self.operations.active_operation_id(conversation_id, user_id) if self.operations else None

    async def append_message(
        self, conversation_id: UUID, user_id: UUID, role: MessageRole, content: str
    ) -> Message:
        message = Message(conversation_id=conversation_id, role=role, content=content)
        saved = await self.conversations.append_message(conversation_id, user_id, message)
        if saved is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        return saved

    async def rename_conversation(
        self, conversation_id: UUID, user_id: UUID, title: str
    ) -> Conversation:
        # 重命名 = 显式标题覆盖（design D2）；校验归属与存在性后只改 title 列。
        conv = await self.conversations.get_by_id(conversation_id, user_id)
        if conv is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        conv.title = title
        await self.conversations.update(conv)
        return conv

    async def delete_conversation(self, conversation_id: UUID, user_id: UUID) -> None:
        # 软删（design D3）：影响 0 行即不存在/已删，映射 404。
        deleted = await self.conversations.soft_delete(conversation_id, user_id)
        if not deleted:
            raise ConversationNotFoundError("conversation not found or not owned")
