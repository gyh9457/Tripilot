from uuid import UUID

from src.domain.entities.conversation import Conversation, Message, MessageRole
from src.domain.exceptions import ConversationNotFoundError
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.domain.interfaces.trip_repository import TripRepository


def _derive_title(content: str | None) -> str:
    """design D6：首条用户消息内容派生为侧边栏标题（截断在应用层，便于单测）。"""
    if not content:
        return "新会话"
    if len(content) > 30:
        return content[:30] + "…"
    return content


class ConversationUseCases:
    def __init__(
        self,
        conversations: ConversationRepository,
        trips: TripRepository,
    ) -> None:
        self.conversations = conversations
        self.trips = trips

    async def create_conversation(
        self, user_id: UUID, trip_id: UUID | None = None
    ) -> Conversation:
        # 先确认关联 trip 存在且归属当前用户，再建会话；
        # 校验失败在「任何写操作之前」抛出，避免留下无关联行程的孤儿会话。
        trip = None
        if trip_id is not None:
            trip = await self.trips.get_by_id(trip_id, user_id)
            if trip is None:
                raise ConversationNotFoundError("trip not found or not owned")

        conv = Conversation(user_id=user_id)
        await self.conversations.create(conv)
        if trip is not None:
            trip.conversation_id = conv.id
            await self.trips.update(trip)
        return conv

    async def list_conversations(
        self, user_id: UUID
    ) -> list[tuple[Conversation, str]]:
        raw = await self.conversations.list_by_user(user_id)
        return [(conv, _derive_title(content)) for conv, content in raw]

    async def get_conversation(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None]:
        result = await self.conversations.get_with_messages(conversation_id, user_id)
        if result is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        return result

    async def append_message(
        self, conversation_id: UUID, user_id: UUID, role: MessageRole, content: str
    ) -> Message:
        message = Message(conversation_id=conversation_id, role=role, content=content)
        saved = await self.conversations.append_message(conversation_id, user_id, message)
        if saved is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        return saved
