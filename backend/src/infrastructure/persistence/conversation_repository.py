from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import delete, func
from sqlalchemy import update as sa_update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlmodel import col, select

from src.domain.entities.conversation import (
    Conversation,
    ConversationListItem,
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
        title=conv.title,
    )


def _model_to_conversation(model: ConversationModel) -> Conversation:
    return Conversation(
        id=model.id,
        user_id=model.user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
        title=model.title,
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

    async def create_once(self, conversation: Conversation) -> Conversation | None:
        stmt = (
            pg_insert(ConversationModel)
            .values(
                id=conversation.id,
                user_id=conversation.user_id,
                created_at=conversation.created_at,
                updated_at=conversation.updated_at,
                title=conversation.title,
            )
            .on_conflict_do_nothing(index_elements=["id"])
        )
        await self.session.execute(stmt)
        await self.session.commit()
        return await self.get_by_id(conversation.id, conversation.user_id)

    async def list_by_user(self, user_id: UUID) -> list[ConversationListItem]:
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
            .where(ConversationModel.deleted_at.is_(None))  # type: ignore[attr-defined]  # 软删过滤
            # SQLModel 字段在类型层被标注为 Python 类型（datetime），
            # 但运行时是 SQLAlchemy Column，.desc()/.asc() 可用；属 SQLModel 已知类型误报。
            .order_by(ConversationModel.updated_at.desc())  # type: ignore[attr-defined]
        )
        rows = result.all()
        # design：外键在 Trip 侧，按 conversation_id 反查各自行程（一次批量查询，避免 N+1）。
        # 与 get_with_messages 的反查模式一致，仅在列表场景按当前用户全部会话批量带出。
        # 一并带出 status：侧边栏需按 GENERATED 判定「已生成行程」，不能只看有无 trip_id。
        conv_ids = [c.id for c, _ in rows]
        trip_map: dict[UUID, tuple[UUID, str]] = {}
        if conv_ids:
            trip_result = await self.session.execute(
                select(
                    TripModel.conversation_id, TripModel.id, TripModel.status
                ).where(
                    TripModel.user_id == user_id,
                    TripModel.conversation_id.in_(conv_ids),  # type: ignore[attr-defined]
                )
            )
            for conv_id, trip_id, trip_status in trip_result.all():
                trip_map[conv_id] = (trip_id, trip_status)
        results: list[ConversationListItem] = []
        for c, content in rows:
            trip = trip_map.get(c.id)
            results.append(
                ConversationListItem(
                    conversation=_model_to_conversation(c),
                    first_message_content=content,
                    trip_id=trip[0] if trip else None,
                    trip_status=trip[1] if trip else None,
                )
            )
        return results

    async def get_with_messages(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None] | None:
        conv_result = await self.session.execute(
            select(ConversationModel).where(
                ConversationModel.id == conversation_id,
                ConversationModel.user_id == user_id,
                ConversationModel.deleted_at.is_(None),  # type: ignore[attr-defined]  # 软删不可读/不可追加
            )
        )
        conv_model = conv_result.scalar_one_or_none()
        if conv_model is None:
            return None

        msg_result = await self.session.execute(
            select(MessageModel)
            .where(MessageModel.conversation_id == conversation_id)
            .order_by(MessageModel.created_at.asc(), MessageModel.id.asc())  # type: ignore[attr-defined]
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
                ConversationModel.deleted_at.is_(None),  # type: ignore[attr-defined]  # 软删不可读/不可追加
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

    async def append_message_once(
        self, conversation_id: UUID, user_id: UUID, message: Message
    ) -> Message | None:
        conv_result = await self.session.execute(
            select(ConversationModel).where(
                ConversationModel.id == conversation_id,
                ConversationModel.user_id == user_id,
                ConversationModel.deleted_at.is_(None),  # type: ignore[attr-defined]
            )
        )
        conv = conv_result.scalar_one_or_none()
        if conv is None:
            return None
        statement = pg_insert(MessageModel).values(
            id=message.id, conversation_id=conversation_id,
            role=message.role.value, content=message.content,
            type=message.type.value if message.type else None,
            created_at=message.created_at,
        ).on_conflict_do_nothing(index_elements=["id"])
        await self.session.execute(statement)
        result = await self.session.execute(select(MessageModel).where(MessageModel.id == message.id))
        stored = result.scalar_one()
        if stored.conversation_id != conversation_id:
            # Never return another conversation's text, even for a colliding UUID.
            await self.session.rollback()
            return None
        domain_message = _model_to_message(stored)
        conv.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        await self.session.commit()
        return domain_message

    async def get_by_id(
        self, conversation_id: UUID, user_id: UUID
    ) -> Conversation | None:
        # 重命名前校验归属与存在性；软删会话视为不存在（conversation-item-actions）。
        result = await self.session.execute(
            select(ConversationModel).where(
                ConversationModel.id == conversation_id,
                ConversationModel.user_id == user_id,
                ConversationModel.deleted_at.is_(None),  # type: ignore[attr-defined]
            )
        )
        model = result.scalar_one_or_none()
        return _model_to_conversation(model) if model is not None else None

    async def update(self, conversation: Conversation) -> None:
        # 定向更新（当前仅 title）；不写 updated_at，保持列表排序稳定（design D3）。
        await self.session.execute(
            sa_update(ConversationModel)
            .where(ConversationModel.id == conversation.id)  # type: ignore[arg-type]
            .values(title=conversation.title)
        )
        await self.session.commit()

    async def soft_delete(self, conversation_id: UUID, user_id: UUID) -> bool:
        # 软删：仅对归属用户且未软删的会话置 deleted_at；影响 0 行即不存在/已删（映射 404）。
        result = await self.session.execute(
            sa_update(ConversationModel)
            .where(
                ConversationModel.id == conversation_id,  # type: ignore[arg-type]
                ConversationModel.user_id == user_id,  # type: ignore[arg-type]
                ConversationModel.deleted_at.is_(None),  # type: ignore[attr-defined]
            )
            .values(deleted_at=datetime.now(timezone.utc).replace(tzinfo=None))
        )
        await self.session.commit()
        return result.rowcount > 0  # type: ignore[attr-defined]

    async def delete_messages_by_type(
        self, conversation_id: UUID, message_type: MessageType
    ) -> None:
        # conversation-native-ui D1：重跑前清除该会话旧的失败消息，避免成功后端气泡残留。
        await self.session.execute(
            delete(MessageModel).where(
                col(MessageModel.conversation_id) == conversation_id,
                col(MessageModel.type) == message_type.value,
            )
        )
        await self.session.commit()
