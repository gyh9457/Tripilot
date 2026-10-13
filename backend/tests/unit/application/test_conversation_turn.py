from dataclasses import replace
from datetime import date
from uuid import uuid4

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.application.use_cases.conversation_turn_use_case import SubmitConversationTurnUseCase
from src.domain.entities.conversation import Conversation, Message, MessageRole, MessageType
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import ConversationMessageConflictError, ConversationNotFoundError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.requirement import ParsedRequirement


def _parsed(action="supplement"):
    return ParsedRequirement(
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 5)),
        preferences=TravelPreferences(budget_level="medium"),
        travelers=["两个人"],
        constraints=["不要迪士尼"],
        intent="planning",
        action=action,
    )


class MemoryConversations:
    def __init__(self, conversation):
        self.conversation = conversation
        self.messages = []

    async def get_with_messages(self, conversation_id, user_id):
        if conversation_id != self.conversation.id or user_id != self.conversation.user_id:
            return None
        return self.conversation, list(self.messages), None

    async def append_message_once(self, conversation_id, user_id, message):
        if conversation_id != self.conversation.id or user_id != self.conversation.user_id:
            return None
        for existing in self.messages:
            if existing.id == message.id:
                return existing
        self.messages.append(message)
        return message


class MemoryTrips:
    def __init__(self, trip=None):
        self.trip = trip

    async def get_by_conversation_id(self, conversation_id, user_id):
        if (
            self.trip
            and self.trip.conversation_id == conversation_id
            and self.trip.user_id == user_id
        ):
            return self.trip
        return None


class FakeExtractor:
    def __init__(self, parsed):
        self.parsed = parsed
        self.contexts = []

    async def parse(self, text, history=None, *, context=None):
        self.contexts.append(context)
        return self.parsed


class FakeGeneration:
    def __init__(self, trip):
        self.trip = trip
        self.contexts = []

    async def create_trip(self, *args, **kwargs):
        self.contexts.append(kwargs["context"])
        return self.trip, False


async def test_turn_uses_only_conversation_history_and_writes_each_message_once():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = MemoryConversations(conv)
    trips = MemoryTrips()
    extractor = FakeExtractor(_parsed())
    uc = SubmitConversationTurnUseCase(conversations, trips, extractor, None)
    first_id, second_id = uuid4(), uuid4()

    await uc.submit(conv.id, user_id, first_id, "下个月去东京")
    result = await uc.submit(conv.id, user_id, second_id, "5 天，两个人，预算中等")
    await uc.submit(conv.id, user_id, second_id, "5 天，两个人，预算中等")

    assert [m.content for m in extractor.contexts[1].history if m.role == "user"] == [
        "下个月去东京"
    ]
    assert extractor.contexts[1].latest_user_text == "5 天，两个人，预算中等"
    assert len([m for m in conversations.messages if m.role == MessageRole.USER]) == 2
    assert len([m for m in conversations.messages if m.role == MessageRole.ASSISTANT]) == 2
    assert result.parsed.destination is not None
    assert result.parsed.destination.city == "东京"


async def test_turn_rejects_foreign_conversation_before_model_or_write():
    conv = Conversation(user_id=uuid4())
    conversations = MemoryConversations(conv)
    extractor = FakeExtractor(_parsed())
    uc = SubmitConversationTurnUseCase(conversations, MemoryTrips(), extractor, None)

    with pytest.raises(ConversationNotFoundError):
        await uc.submit(conv.id, uuid4(), uuid4(), "去东京")

    assert conversations.messages == []
    assert extractor.contexts == []


async def test_refinement_captures_old_trip_before_generation_upsert():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    old_trip = Trip(
        user_id=user_id,
        conversation_id=conv.id,
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 5)),
        preferences=TravelPreferences(budget_level="medium"),
        status=TripStatus.GENERATED,
        days=[Day(day_number=1, items=[TripItem(type="hotel", name="旧酒店")])],
    )
    generation = FakeGeneration(old_trip)
    extractor = FakeExtractor(_parsed("revise"))
    uc = SubmitConversationTurnUseCase(
        MemoryConversations(conv), MemoryTrips(old_trip), extractor, generation
    )

    result = await uc.submit(conv.id, user_id, uuid4(), "只换酒店，不要修改景点")

    assert result.trip is old_trip
    assert generation.contexts[0].trip_summary["days"][0]["items"][0]["name"] == "旧酒店"
    assert generation.contexts[0].requirement.constraints == ["不要迪士尼"]


async def test_turn_rejects_same_message_id_with_different_text():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    uc = SubmitConversationTurnUseCase(
        MemoryConversations(conv), MemoryTrips(), FakeExtractor(_parsed()), None
    )
    message_id = uuid4()
    await uc.submit(conv.id, user_id, message_id, "去东京")
    with pytest.raises(ConversationMessageConflictError):
        await uc.submit(conv.id, user_id, message_id, "去巴黎")


async def test_parse_failure_preserves_user_message_without_assistant():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = MemoryConversations(conv)

    class FailingExtractor:
        async def parse(self, text, history=None, *, context=None):
            raise ValueError("invalid model output")

    uc = SubmitConversationTurnUseCase(conversations, MemoryTrips(), FailingExtractor(), None)
    message_id = uuid4()
    with pytest.raises(ValueError):
        await uc.submit(conv.id, user_id, message_id, "去东京")
    assert [m.id for m in conversations.messages] == [message_id]


async def test_context_span_attributes_never_contain_message_or_secrets():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = MemoryConversations(conv)
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")
    uc = SubmitConversationTurnUseCase(conversations, MemoryTrips(), FakeExtractor(_parsed()), None)
    with tracer.start_as_current_span("turn"):
        await uc.submit(conv.id, user_id, uuid4(), "去东京 Bearer aaa.bbb.ccc a@example.com")
    span = exporter.get_finished_spans()[0]
    attrs = {k: v for k, v in (span.attributes or {}).items() if k.startswith("tripilot.context.")}
    assert set(attrs) == {
        "tripilot.context.history_used",
        "tripilot.context.message_count",
        "tripilot.context.trip_included",
        "tripilot.context.truncated",
        "tripilot.context.character_count",
        "tripilot.context.redaction_count",
    }
    assert all(type(value) in (bool, int) for value in attrs.values())
    serialized = str(span.attributes) + str(span.events)
    assert "aaa.bbb.ccc" not in serialized
    assert "a@example.com" not in serialized
    assert "去东京" not in serialized


async def test_user_persistence_failure_stops_before_extraction():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)

    class FailingConversations(MemoryConversations):
        async def append_message_once(self, conversation_id, user_id, message):
            raise RuntimeError("database unavailable")

    extractor = FakeExtractor(_parsed())
    uc = SubmitConversationTurnUseCase(FailingConversations(conv), MemoryTrips(), extractor, None)
    with pytest.raises(RuntimeError, match="database unavailable"):
        await uc.submit(conv.id, user_id, uuid4(), "去东京")
    assert extractor.contexts == []


async def test_assistant_persistence_failure_preserves_single_user_message():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)

    class FailingAssistantConversations(MemoryConversations):
        async def append_message_once(self, conversation_id, user_id, message):
            if message.role == MessageRole.ASSISTANT:
                raise RuntimeError("assistant write failed")
            return await super().append_message_once(conversation_id, user_id, message)

    conversations = FailingAssistantConversations(conv)
    uc = SubmitConversationTurnUseCase(conversations, MemoryTrips(), FakeExtractor(_parsed()), None)
    message_id = uuid4()
    for _ in range(2):
        with pytest.raises(RuntimeError, match="assistant write failed"):
            await uc.submit(conv.id, user_id, message_id, "去东京")
    assert [m.id for m in conversations.messages] == [message_id]


async def test_generation_failure_preserves_only_user_turn_for_retry():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = MemoryConversations(conv)

    class FailingGeneration:
        async def create_trip(self, *args, **kwargs):
            raise RuntimeError("queue unavailable")

    uc = SubmitConversationTurnUseCase(
        conversations, MemoryTrips(), FakeExtractor(_parsed("confirm")), FailingGeneration()
    )
    with pytest.raises(RuntimeError, match="queue unavailable"):
        await uc.submit(conv.id, user_id, uuid4(), "生成")
    assert [m.role for m in conversations.messages] == [MessageRole.USER]


async def test_failed_generation_retry_rebuilds_context_from_database():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    trip = Trip(
        user_id=user_id,
        conversation_id=conv.id,
        destination=Destination("东京", "日本"),
        date_range=DateRange(date(2026, 10, 1), date(2026, 10, 5)),
        preferences=TravelPreferences(),
        status=TripStatus.PLANNING,
        days=[Day(day_number=1, items=[TripItem(type="hotel", name="旧酒店")])],
    )
    conversations = MemoryConversations(conv)
    conversations.messages = [
        Message(conversation_id=conv.id, role=MessageRole.USER, content="去东京 5 天"),
        Message(
            conversation_id=conv.id,
            role=MessageRole.ASSISTANT,
            type=MessageType.GENERATION_FAILED,
            content="failed",
        ),
    ]
    generation = FakeGeneration(trip)
    uc = SubmitConversationTurnUseCase(
        conversations, MemoryTrips(trip), FakeExtractor(_parsed()), generation
    )
    retried = await uc.retry_generation(conv.id, user_id)
    assert retried is trip
    assert generation.contexts[0].trip_summary["days"][0]["items"][0]["name"] == "旧酒店"
    assert all(m.content != "failed" for m in generation.contexts[0].history)


async def test_off_topic_streak_is_restored_from_persisted_replies():
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    conversations = MemoryConversations(conv)
    off_topic = _parsed()
    uc = SubmitConversationTurnUseCase(
        conversations, MemoryTrips(), FakeExtractor(replace(off_topic, intent="off_topic")), None
    )
    first = await uc.submit(conv.id, user_id, uuid4(), "帮我写代码")
    second = await uc.submit(conv.id, user_id, uuid4(), "继续写代码")
    assert first.assistant_message.content.startswith("我专注旅行规划")
    assert second.assistant_message.content.startswith("我是旅行规划助手")


@pytest.mark.parametrize('existing_trip', [False, True])
async def test_model_long_dates_are_rejected_before_create_or_regenerate(existing_trip):
    from src.domain.exceptions import InvalidDateRangeError
    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    trip = Trip(user_id=user_id, conversation_id=conv.id, destination=Destination('Tokyo', 'Japan'), date_range=DateRange(date(2026, 1, 1), date(2026, 1, 2)))
    trip.status = TripStatus.GENERATED
    parsed = replace(_parsed('confirm'), date_range=DateRange(date(2026, 1, 1), date(2026, 1, 31)))
    generation = FakeGeneration(trip)
    use_case = SubmitConversationTurnUseCase(MemoryConversations(conv), MemoryTrips(trip if existing_trip else None), FakeExtractor(parsed), generation)
    with pytest.raises(InvalidDateRangeError):
        await use_case.submit(conv.id, user_id, uuid4(), '生成')
    assert generation.contexts == []
    assert trip.date_range.num_days == 2


@pytest.mark.parametrize('field', ['travelers', 'constraints', 'must_visit', 'missing_required'])
@pytest.mark.parametrize('values', [['x'] * 51, ['x' * 2001]])
async def test_retry_rejects_extracted_lists_before_regeneration(field, values):
    from src.domain.exceptions import RequirementLimitError

    user_id = uuid4()
    conv = Conversation(user_id=user_id)
    trip = Trip(
        user_id=user_id, conversation_id=conv.id,
        destination=Destination('Tokyo', 'Japan'),
        date_range=DateRange(date(2026, 1, 1), date(2026, 1, 2)),
        preferences=TravelPreferences(), status=TripStatus.PLANNING,
    )
    conversations = MemoryConversations(conv)
    conversations.messages = [
        Message(conversation_id=conv.id, role=MessageRole.USER, content='生成'),
        Message(conversation_id=conv.id, role=MessageRole.ASSISTANT,
                type=MessageType.GENERATION_FAILED, content='failed'),
    ]
    original_messages = list(conversations.messages)
    generation = FakeGeneration(trip)
    extractor = FakeExtractor(replace(_parsed(), **{field: values}))
    use_case = SubmitConversationTurnUseCase(conversations, MemoryTrips(trip), extractor, generation)

    with pytest.raises(RequirementLimitError) as caught:
        await use_case.retry_generation(conv.id, user_id)

    assert caught.value.http_status == 422
    assert generation.contexts == []
    assert conversations.messages == original_messages
    assert trip.date_range.num_days == 2
    assert trip.status == TripStatus.PLANNING
