from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, func
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import select

from src.domain.entities.conversation import (
    Conversation,
    Message,
    MessageRole,
    MessageType,
)
from src.domain.interfaces.conversation_repository import ConversationRepository
from src.infrastructure.persistence.models import (
    ConversationModel,
    MessageModel,
    TripModel,
)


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
        # 语义类型列：枚举值或 None；首次持久化失败消息时写 GENERATION_FAILED。
        # 无 DB CHECK 约束；值合法性由应用层 MessageType 枚举保证（设计决策 5）。
        type=message.type.value if message.type is not None else None,
        created_at=message.created_at,
    )


def _model_to_message(model: MessageModel) -> Message:
    return Message(
        id=model.id,
        conversation_id=model.conversation_id,
        role=MessageRole(model.role),
        content=model.content,
        type=MessageType(model.type) if model.type is not None else None,
        created_at=model.created_at,
    )


class SQLModelConversationRepository(ConversationRepository):
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, conversation: Conversation) -> Conversation:
        self.session.add(_conversation_to_model(conversation))
        await self.session.commit()
        return conversation

    async def list_by_user(
        self, user_id: UUID
    ) -> list[tuple[Conversation, str | None]]:
        # design D6：单次查询带出每个会话的首条用户消息内容（取最早一条），避免 N+1。
        # 窗口函数按会话分区、按 created_at 升序编号，取 rownum=1 者，再外联会话表。
        row_num = (
            func.row_number()
            .over(
                partition_by=MessageModel.conversation_id,  # type: ignore[arg-type]
                order_by=MessageModel.created_at,  # type: ignore[arg-type]
            )
            .label("rn")
        )
        first_user = (
            select(
                MessageModel.conversation_id,
                MessageModel.content,
                row_num,
            )
            .where(MessageModel.role == MessageRole.USER.value)
            .cte("first_user_msg")
        )
        first_user_msg = (
            select(first_user.c.conversation_id, first_user.c.content)
            .where(first_user.c.rn == 1)
            .subquery()
        )
        result = await self.session.execute(
            select(ConversationModel, first_user_msg.c.content)
            .outerjoin(
                first_user_msg,
                ConversationModel.id == first_user_msg.c.conversation_id,  # type: ignore[arg-type]
            )
            .where(ConversationModel.user_id == user_id)
            # SQLModel 字段在类型层被标注为 Python 类型（datetime），
            # 但运行时是 SQLAlchemy Column，.desc()/.asc() 可用；属 SQLModel 已知类型误报。
            .order_by(ConversationModel.updated_at.desc())  # type: ignore[attr-defined]
        )
        rows = result.all()
        return [(_model_to_conversation(c), content) for c, content in rows]

    async def get_with_messages(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None] | None:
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

        # design D1：外键在 Trip 侧，按 conversation_id 反查所属行程（加 user 条件防越权）。
        trip_result = await self.session.execute(
            select(TripModel.id).where(
                TripModel.conversation_id == conversation_id,
                TripModel.user_id == user_id,
            )
        )
        trip_id = trip_result.scalar_one_or_none()
        return _model_to_conversation(conv_model), messages, trip_id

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

    async def delete_messages_by_type(
        self, conversation_id: UUID, message_type: MessageType
    ) -> None:
        # conversation-native-ui D1：重跑前清除该会话旧的失败消息，避免成功后端气泡残留。
        await self.session.execute(
            delete(MessageModel).where(
                MessageModel.conversation_id == conversation_id,
                MessageModel.type == message_type.value,
            )
        )
        await self.session.commit()
