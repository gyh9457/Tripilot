from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.domain.entities.conversation import Conversation, Message, MessageRole
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.infrastructure.persistence.models import ConversationModel, MessageModel


def _conversation_to_model(conv: Conversation) -> ConversationModel:
    return ConversationModel(
        id=conv.id,
        user_id=conv.user_id,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
    )


def _model_to_conversation(model: ConversationModel) -> Conversation:
    return Conversation(
        id=model.id,
        user_id=model.user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _message_to_model(message: Message) -> MessageModel:
    return MessageModel(
        id=message.id,
        conversation_id=message.conversation_id,
        role=message.role.value,
        content=message.content,
        created_at=message.created_at,
    )


def _model_to_message(model: MessageModel) -> Message:
    return Message(
        id=model.id,
        conversation_id=model.conversation_id,
        role=MessageRole(model.role),
        content=model.content,
        created_at=model.created_at,
    )


class SQLModelConversationRepository(ConversationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, conversation: Conversation) -> Conversation:
        self.session.add(_conversation_to_model(conversation))
        await self.session.commit()
        return conversation

    async def list_by_user(self, user_id: UUID) -> list[Conversation]:
        result = await self.session.execute(
            select(ConversationModel)
            .where(ConversationModel.user_id == user_id)
            # SQLModel 字段在类型层被标注为 Python 类型（datetime），
            # 但运行时是 SQLAlchemy Column，.desc()/.asc() 可用；属 SQLModel 已知类型误报。
            .order_by(ConversationModel.updated_at.desc())  # type: ignore[attr-defined]
        )
        return [_model_to_conversation(m) for m in result.scalars().all()]

    async def get_with_messages(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message]] | None:
        conv_result = await self.session.execute(
            select(ConversationModel).where(
                ConversationModel.id == conversation_id,
                ConversationModel.user_id == user_id,
            )
        )
        conv_model = conv_result.scalar_one_or_none()
        if conv_model is None:
            return None

        msg_result = await self.session.execute(
            select(MessageModel)
            .where(MessageModel.conversation_id == conversation_id)
            .order_by(MessageModel.created_at.asc())  # type: ignore[attr-defined]
        )
        messages = [_model_to_message(m) for m in msg_result.scalars().all()]
        return _model_to_conversation(conv_model), messages

    async def append_message(
        self, conversation_id: UUID, user_id: UUID, message: Message
    ) -> Message | None:
        conv_result = await self.session.execute(
            select(ConversationModel).where(
                ConversationModel.id == conversation_id,
                ConversationModel.user_id == user_id,
            )
        )
        conv_model = conv_result.scalar_one_or_none()
        if conv_model is None:
            return None

        message.conversation_id = conversation_id
        conv_model.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)  # 最近活动排序
        self.session.add(_message_to_model(message))
        await self.session.commit()
        return message
