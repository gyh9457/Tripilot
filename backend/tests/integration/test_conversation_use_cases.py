import asyncio
from datetime import date
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.use_cases.conversation_use_cases import ConversationUseCases
from src.domain.entities.conversation import Message, MessageRole
from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import ConversationNotFoundError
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


def _uc(session: AsyncSession) -> ConversationUseCases:
    return ConversationUseCases(
        conversations=SQLModelConversationRepository(session),
        trips=SQLModelTripRepository(session),
    )


async def test_create_and_list(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        conv = await uc.create_conversation(user_id)
        convs = await uc.list_conversations(user_id)
        assert len(convs) == 1
        assert convs[0].conversation.id == conv.id


async def test_create_with_client_id_is_idempotent_under_concurrency(db_engine):
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession)
    async with session_factory() as seed:
        user_id = await _make_user(seed)
    client_id = uuid4()

    async def create():
        async with session_factory() as session:
            return await _uc(session).create_conversation(
                user_id, client_conversation_id=client_id
            )

    first, second = await asyncio.gather(create(), create())
    assert first.id == second.id == client_id
    async with session_factory() as verify:
        assert [item.conversation.id for item in await _uc(verify).list_conversations(user_id)] == [client_id]


async def test_get_conversation_raises_for_unknown(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        with pytest.raises(ConversationNotFoundError):
            await uc.get_conversation(uuid4(), user_id)


async def test_append_message_roundtrip_and_404(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        conv = await uc.create_conversation(user_id)

        msg = await uc.append_message(conv.id, user_id, MessageRole.USER, "hi")
        assert msg.content == "hi"
        assert msg.role == MessageRole.USER

        _c, msgs, _trip_id = await uc.get_conversation(conv.id, user_id)
        assert [m.content for m in msgs] == ["hi"]

        with pytest.raises(ConversationNotFoundError):
            await uc.append_message(uuid4(), user_id, MessageRole.USER, "x")


async def test_create_conversation_links_owned_trip_1to1(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        trip_repo = SQLModelTripRepository(session)

        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)

        conv = await uc.create_conversation(user_id, trip_id=trip.id)

        got = await trip_repo.get_by_id(trip.id, user_id)
        assert got is not None
        assert got.conversation_id == conv.id


async def test_create_conversation_with_unknown_trip_raises(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        with pytest.raises(ConversationNotFoundError):
            await uc.create_conversation(user_id, trip_id=uuid4())
        # 校验失败不应留下孤儿会话（原子性：未建会话）
        assert await uc.list_conversations(user_id) == []


async def test_list_conversations_derives_title(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)

        # 空会话 → 回退「新对话」
        empty = await uc.create_conversation(user_id)
        # 超长首条用户消息 → 截断到 30 字符 + 「…」
        long_conv = await uc.create_conversation(user_id)
        await uc.append_message(long_conv.id, user_id, MessageRole.USER, "学" * 50)
        # 短首条用户消息 → 不截断
        short_conv = await uc.create_conversation(user_id)
        await uc.append_message(short_conv.id, user_id, MessageRole.USER, "北京三日游")

        convs = {
            item.conversation.id: item.title
            for item in await uc.list_conversations(user_id)
        }
        assert convs[empty.id] == "新对话"
        assert convs[long_conv.id] == "学" * 30 + "…"
        assert convs[short_conv.id] == "北京三日游"


async def test_list_conversations_includes_trip_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        trip_repo = SQLModelTripRepository(session)

        linked = await uc.create_conversation(user_id)
        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)
        trip.conversation_id = linked.id
        await trip_repo.update(trip)

        orphan = await uc.create_conversation(user_id)

        listed = await uc.list_conversations(user_id)
        by_id = {
            item.conversation.id: (item.trip_id, item.trip_status) for item in listed
        }
        assert by_id[linked.id] == (trip.id, TripStatus.GENERATED.value)
        assert by_id[orphan.id] == (None, None)


async def test_get_conversation_returns_trip_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        trip_repo = SQLModelTripRepository(session)

        conv = await uc.create_conversation(user_id)
        _c, _msgs, trip_id = await uc.get_conversation(conv.id, user_id)
        assert trip_id is None

        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)
        trip.conversation_id = conv.id
        await trip_repo.update(trip)

        _c, _msgs, trip_id = await uc.get_conversation(conv.id, user_id)
        assert trip_id == trip.id


async def test_rename_conversation_overrides_title(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        conv = await uc.create_conversation(user_id)
        await uc.append_message(conv.id, user_id, MessageRole.USER, "派生标题")

        renamed = await uc.rename_conversation(conv.id, user_id, "我的东京之行")
        assert renamed.title == "我的东京之行"

        # 列表项标题应优先返回覆盖值而非派生
        convs = {
            item.conversation.id: item.title
            for item in await uc.list_conversations(user_id)
        }
        assert convs[conv.id] == "我的东京之行"


async def test_rename_conversation_unknown_raises(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        with pytest.raises(ConversationNotFoundError):
            await uc.rename_conversation(uuid4(), user_id, "x")


async def test_delete_conversation_soft_deletes(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        conv = await uc.create_conversation(user_id)

        await uc.delete_conversation(conv.id, user_id)
        # 软删后列表不再包含
        assert await uc.list_conversations(user_id) == []
        # 详情 404
        with pytest.raises(ConversationNotFoundError):
            await uc.get_conversation(conv.id, user_id)
        # 重复删除同样 404
        with pytest.raises(ConversationNotFoundError):
            await uc.delete_conversation(conv.id, user_id)


async def test_delete_conversation_unknown_raises(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        uc = _uc(session)
        with pytest.raises(ConversationNotFoundError):
            await uc.delete_conversation(uuid4(), user_id)
