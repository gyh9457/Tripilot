from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.domain.entities.conversation import Conversation, Message, MessageRole
from src.domain.entities.trip import Trip, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.persistence.conversation_repository import (
    SQLModelConversationRepository,
)
from src.infrastructure.persistence.models import UserModel
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


async def _make_user(session: AsyncSession) -> UUID:
    user_id = uuid4()
    session.add(
        UserModel(id=user_id, email=f"{user_id.hex[:8]}@test.com", hashed_password="h")
    )
    await session.commit()
    return user_id


async def test_create_and_list_ordered_by_recent_activity(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        c1 = await repo.create(Conversation(user_id=user_id))
        c2 = await repo.create(Conversation(user_id=user_id))
        # 触碰 c1，使其 updated_at 晚于 c2
        await repo.append_message(
            c1.id, user_id, Message(conversation_id=c1.id, role=MessageRole.USER, content="hi")
        )
        convs = await repo.list_by_user(user_id)
        assert [c.id for c in convs] == [c1.id, c2.id]


async def test_get_with_messages_ownership_and_order(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        conv = await repo.create(Conversation(user_id=user_id))
        await repo.append_message(
            conv.id, user_id, Message(conversation_id=conv.id, role=MessageRole.USER, content="q1")
        )
        await repo.append_message(
            conv.id,
            user_id,
            Message(conversation_id=conv.id, role=MessageRole.ASSISTANT, content="a1"),
        )

        result = await repo.get_with_messages(conv.id, user_id)
        assert result is not None
        c, msgs = result
        assert c.id == conv.id
        assert [m.content for m in msgs] == ["q1", "a1"]
        assert msgs[0].role == MessageRole.USER

        # 非所有者返回 None（路由据此映射 404，不泄露存在性）
        assert await repo.get_with_messages(conv.id, uuid4()) is None


async def test_append_message_returns_none_for_unknown_conversation(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        saved = await repo.append_message(
            uuid4(), user_id, Message(conversation_id=uuid4(), role=MessageRole.USER, content="x")
        )
        assert saved is None


async def test_trip_conversation_id_roundtrip(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        trip_repo = SQLModelTripRepository(session)
        user_id = await _make_user(session)
        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.DRAFT,
        )
        await trip_repo.save(trip)

        conv_repo = SQLModelConversationRepository(session)
        conv = await conv_repo.create(Conversation(user_id=user_id))

        trip.conversation_id = conv.id
        await trip_repo.update(trip)

        got = await trip_repo.get_by_id(trip.id, user_id)
        assert got is not None
        assert got.conversation_id == conv.id
