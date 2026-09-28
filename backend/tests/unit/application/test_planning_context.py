import json
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from src.application.planning_context import build_planning_context, with_requirement
from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.entities.trip import Day, Trip, TripItem
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement


def _message(conversation_id, content, *, minute=0, role=MessageRole.USER, type=None):
    return Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        type=type,
        created_at=datetime(2026, 9, 23, 10, 0, tzinfo=UTC) + timedelta(minutes=minute),
    )


def test_context_uses_only_owned_planning_history_and_latest_once():
    conversation_id, other_id = uuid4(), uuid4()
    old = _message(conversation_id, "去东京", minute=1)
    reply = _message(conversation_id, "打算什么时候去？", minute=2, role=MessageRole.ASSISTANT)
    failure = _message(
        conversation_id,
        "GENERATION_FAILED database connection string",
        minute=3,
        role=MessageRole.ASSISTANT,
        type=MessageType.GENERATION_FAILED,
    )
    current = _message(conversation_id, "5 天，两个人", minute=4)
    foreign = _message(other_id, "去巴黎", minute=5)

    result = build_planning_context(
        [foreign, current, failure, reply, old], conversation_id, current.id, current.content
    )

    assert [(m.role, m.content) for m in result.history] == [
        ("user", "去东京"),
        ("assistant", "打算什么时候去？"),
    ]
    assert result.latest_user_text == "5 天，两个人"
    assert result.message_count == 2
    assert result.trip_summary is None


def test_fixed_off_topic_exchange_is_excluded_from_planning_history():
    conversation_id = uuid4()
    messages = [
        _message(conversation_id, "去东京", minute=1),
        _message(conversation_id, "什么时候去？", minute=2, role=MessageRole.ASSISTANT),
        _message(conversation_id, "帮我写代码", minute=3),
        _message(
            conversation_id,
            "我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你安排。",
            minute=4,
            role=MessageRole.ASSISTANT,
        ),
    ]
    result = build_planning_context(messages, conversation_id, uuid4(), "五天")
    assert [m.content for m in result.history] == ["去东京", "什么时候去？"]


def test_context_keeps_recent_messages_with_deterministic_budget():
    conversation_id = uuid4()
    messages = [_message(conversation_id, f"第 {n} 轮", minute=n) for n in range(15)]

    result = build_planning_context(messages, conversation_id, uuid4(), "继续")

    assert [m.content for m in result.history] == [f"第 {n} 轮" for n in range(3, 15)]
    assert result.truncated is True


def test_context_enforces_character_and_per_message_limits():
    conversation_id = uuid4()
    messages = [
        _message(conversation_id, "x" * 2499 + str(index), minute=index) for index in range(6)
    ]
    result = build_planning_context(messages, conversation_id, uuid4(), "继续")
    assert result.message_count == 4
    assert [message.content[-1] for message in result.history] == ["2", "3", "4", "5"]
    assert all(len(message.content) == 2000 for message in result.history)
    assert result.truncated


def test_context_redacts_credentials_before_model_input():
    conversation_id = uuid4()
    secret = "aaa.bbb.ccc"
    old = _message(conversation_id, "邮箱 a@example.com；Cookie: sid=private-value")

    result = build_planning_context([old], conversation_id, uuid4(), f"Bearer {secret}，去东京")

    combined = result.history[0].content + result.latest_user_text
    assert "a@example.com" not in combined
    assert "private-value" not in combined
    assert secret not in combined
    assert "去东京" in combined
    assert result.redaction_count >= 3


def test_structured_requirement_snapshot_is_redacted_before_queue():
    conversation_id = uuid4()
    context = build_planning_context([], conversation_id, uuid4(), "去东京")
    parsed = ParsedRequirement(
        destination=Destination("东京", "日本"),
        date_range=None,
        preferences=TravelPreferences(interests=["美食 a@example.com"]),
        constraints=["Bearer aaa.bbb.ccc"],
    )
    snap = with_requirement(context, parsed)
    assert snap.requirement is not None
    assert "a@example.com" not in str(snap.requirement)
    assert "aaa.bbb.ccc" not in str(snap.requirement)
    assert snap.redaction_count >= 2


def test_trip_summary_has_a_hard_character_budget_even_with_many_days():
    conversation_id, user_id = uuid4(), uuid4()
    trip = Trip(
        user_id=user_id,
        conversation_id=conversation_id,
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 2)),
        preferences=TravelPreferences(),
        days=[Day(day_number=number) for number in range(400)],
    )
    context = build_planning_context([], conversation_id, uuid4(), "调整", trip=trip)
    assert context.trip_summary is not None
    assert len(json.dumps(context.trip_summary, ensure_ascii=False)) <= 8000
    assert context.truncated


def test_trip_summary_has_daily_baseline_without_internal_fields():
    conversation_id, user_id = uuid4(), uuid4()
    trip = Trip(
        user_id=user_id,
        conversation_id=conversation_id,
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 3)),
        preferences=TravelPreferences(budget_level="medium"),
        days=[
            Day(day_number=1, items=[TripItem(type="hotel", name="旧酒店", description="private")]),
            Day(day_number=2, items=[TripItem(type="activity", name="高尾山")]),
            Day(day_number=3, items=[TripItem(type="activity", name="浅草寺")]),
        ],
    )

    result = build_planning_context([], conversation_id, uuid4(), "只换酒店", trip=trip)

    assert result.trip_summary is not None
    assert [day["day_number"] for day in result.trip_summary["days"]] == [1, 2, 3]
    assert result.trip_summary["days"][0]["items"][0]["name"] == "旧酒店"
    assert result.trip_summary["days"][2]["items"][0]["name"] == "浅草寺"
    assert "private" not in str(result.trip_summary)
    assert str(user_id) not in str(result.trip_summary)
    assert str(trip.id) not in str(result.trip_summary)


@pytest.mark.parametrize(
    "instruction",
    [
        "第二天不要爬山，换成室内活动",
        "保留第一天，第三天轻松一点",
        "预算降低一些，其他安排不要动",
        "换掉酒店，不要修改景点",
    ],
)
def test_relative_refinements_keep_old_trip_and_latest_instruction(instruction):
    conversation_id, user_id = uuid4(), uuid4()
    trip = Trip(
        user_id=user_id,
        conversation_id=conversation_id,
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 3)),
        preferences=TravelPreferences(budget_level="medium"),
        days=[
            Day(day_number=1, items=[TripItem(type="attraction", name="浅草寺")]),
            Day(day_number=2, items=[TripItem(type="activity", name="高尾山")]),
            Day(day_number=3, items=[TripItem(type="hotel", name="旧酒店")]),
        ],
    )
    context = build_planning_context([], conversation_id, uuid4(), instruction, trip=trip)
    assert context.latest_user_text == instruction
    assert context.trip_summary is not None
    assert [day["items"][0]["name"] for day in context.trip_summary["days"]] == [
        "浅草寺",
        "高尾山",
        "旧酒店",
    ]
    assert context.trip_summary["preferences"]["budget_level"] == "medium"
