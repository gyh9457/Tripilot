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
from tests.integration.sql_count import count_selects


async def test_append_message_once_is_idempotent_and_owned(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        conv = await repo.create(Conversation(user_id=user_id))
        message = Message(conversation_id=conv.id, role=MessageRole.USER, content="去东京")
        first = await repo.append_message_once(conv.id, user_id, message)
        second = await repo.append_message_once(conv.id, user_id, message)
        assert first is not None and second is not None
        assert first.id == second.id
        detail = await repo.get_with_messages(conv.id, user_id)
        assert detail is not None
        assert [m.id for m in detail[1]] == [message.id]
        assert await repo.append_message_once(conv.id, uuid4(), Message(id=message.id,
            conversation_id=conv.id, content="foreign")) is None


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
        assert [item.conversation.id for item in convs] == [c1.id, c2.id]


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
        c, msgs, _trip_id = result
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
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)

        conv_repo = SQLModelConversationRepository(session)
        conv = await conv_repo.create(Conversation(user_id=user_id))

        trip.conversation_id = conv.id
        await trip_repo.update(trip)

        got = await trip_repo.get_by_id(trip.id, user_id)
        assert got is not None
        assert got.conversation_id == conv.id


async def test_list_by_user_returns_first_user_message(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        expected = []
        for i in range(3):
            conv = await repo.create(Conversation(user_id=user_id))
            # 首条是用户消息，后跟助手消息；应取最早的用户消息
            await repo.append_message(
                conv.id,
                user_id,
                Message(conversation_id=conv.id, role=MessageRole.ASSISTANT, content="bot"),
            )
            await repo.append_message(
                conv.id,
                user_id,
                Message(conversation_id=conv.id, role=MessageRole.USER, content=f"首个问题 {i}"),
            )
            expected.append(f"首个问题 {i}")

        rows = await repo.list_by_user(user_id)
        assert len(rows) == 3
        titles = [item.first_message_content for item in rows]
        assert set(titles) == set(expected)


async def test_list_message_presence_ignores_title_and_assistant_only(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        empty = await repo.create(Conversation(user_id=user_id, title="东京之旅"))
        assistant_only = await repo.create(Conversation(user_id=user_id))
        await repo.append_message(
            assistant_only.id, user_id,
            Message(conversation_id=assistant_only.id, role=MessageRole.ASSISTANT, content="你好"),
        )
        populated = await repo.create(Conversation(user_id=user_id, title="新对话"))
        await repo.append_message(
            populated.id, user_id,
            Message(conversation_id=populated.id, role=MessageRole.USER, content=""),
        )
        by_id = {item.conversation.id: item.has_user_message for item in await repo.list_by_user(user_id)}
        assert by_id == {empty.id: False, assistant_only.id: False, populated.id: True}


async def test_list_by_user_includes_trip_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        user_id = await _make_user(session)
        trip_repo = SQLModelTripRepository(session)
        conv_repo = SQLModelConversationRepository(session)

        linked = await conv_repo.create(Conversation(user_id=user_id))
        await conv_repo.append_message(
            linked.id, user_id, Message(conversation_id=linked.id, role=MessageRole.USER, content="带行程")
        )
        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)
        trip.conversation_id = linked.id
        await trip_repo.update(trip)

        orphan = await conv_repo.create(Conversation(user_id=user_id))

        listed = await conv_repo.list_by_user(user_id)
        by_id = {
            item.conversation.id: (item.trip_id, item.trip_status) for item in listed
        }
        # 已关联行程：带出 trip_id 与状态（GENERATED）
        assert by_id[linked.id] == (trip.id, TripStatus.GENERATED.value)
        # 未关联行程：trip_id 与状态均为 None
        assert by_id[orphan.id] == (None, None)


async def test_list_by_user_single_query_no_n_plus_one(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as seed:
        repo = SQLModelConversationRepository(seed)
        user_id = await _make_user(seed)
        for i in range(3):
            conv = await repo.create(Conversation(user_id=user_id))
            await repo.append_message(
                conv.id, user_id, Message(conversation_id=conv.id, role=MessageRole.USER, content=f"q{i}")
            )

    # 3 个会话：主查询 1 条（窗口函数带首条用户消息）+ 批量行程反查 1 条 = 常数 2
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as s3:
        with count_selects(db_engine) as c3:
            await SQLModelConversationRepository(s3).list_by_user(user_id)
    assert c3["count"] == 2

    # 增到 6 个会话：SELECT 数不变（证明行程是批量反查、无 N+1）
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as grow:
        repo = SQLModelConversationRepository(grow)
        for i in range(3, 6):
            conv = await repo.create(Conversation(user_id=user_id))
            await repo.append_message(
                conv.id, user_id, Message(conversation_id=conv.id, role=MessageRole.USER, content=f"q{i}")
            )
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as s6:
        with count_selects(db_engine) as c6:
            await SQLModelConversationRepository(s6).list_by_user(user_id)
    assert c6["count"] == c3["count"]


async def test_get_with_messages_includes_trip_id(db_engine):
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        trip_repo = SQLModelTripRepository(session)
        conv_repo = SQLModelConversationRepository(session)
        user_id = await _make_user(session)
        other = await _make_user(session)

        conv = await conv_repo.create(Conversation(user_id=user_id))
        await conv_repo.append_message(
            conv.id, user_id, Message(conversation_id=conv.id, role=MessageRole.USER, content="hi")
        )

        # 未关联行程 → trip_id 为 None
        r_none = await conv_repo.get_with_messages(conv.id, user_id)
        assert r_none is not None
        assert r_none[2] is None

        # 关联行程 → 返回该 trip id
        trip = Trip(
            user_id=user_id,
            destination=Destination("东京", "日本"),
            date_range=DateRange(date(2026, 9, 1), date(2026, 9, 3)),
            status=TripStatus.GENERATED,
        )
        await trip_repo.save(trip)
        trip.conversation_id = conv.id
        await trip_repo.update(trip)

        r_linked = await conv_repo.get_with_messages(conv.id, user_id)
        assert r_linked is not None
        assert r_linked[2] == trip.id

        # 跨用户隔离：conversation_id 唯一约束保证一会话一行程（uq_trips_conversation_id），
        # 同会话无法挂两条行程，故无法构造「other 的行程指向本会话」的脏数据。
        # 用户隔离必须在会话查询处生效，非所有者连消息也不可读取。
        r_other = await conv_repo.get_with_messages(conv.id, other)
        assert r_other is None
