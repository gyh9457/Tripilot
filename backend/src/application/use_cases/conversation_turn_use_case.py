"""One authenticated planning turn, with the database as its context source."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID, uuid5

from opentelemetry import trace

from src.application.planning_context import build_planning_context, with_requirement
from src.application.requirement_limits import validate_parsed_requirement
from src.domain.entities.conversation import Conversation, Message, MessageRole, MessageType
from src.domain.entities.trip import Trip, TripStatus
from src.domain.exceptions import ConversationMessageConflictError, ConversationNotFoundError
from src.domain.value_objects.planning_context import PlanningContext
from src.domain.value_objects.requirement import ParsedRequirement


@dataclass(frozen=True)
class TurnResult:
    parsed: ParsedRequirement
    user_message: Message
    assistant_message: Message
    trip: Trip | None
    revision: dict | None = None


class TurnConversations(Protocol):
    async def get_with_messages(
        self, conversation_id: UUID, user_id: UUID
    ) -> tuple[Conversation, list[Message], UUID | None] | None: ...
    async def append_message_once(
        self, conversation_id: UUID, user_id: UUID, message: Message
    ) -> Message | None: ...


class TurnTrips(Protocol):
    async def get_by_conversation_id(self, conversation_id: UUID, user_id: UUID) -> Trip | None: ...


class TurnExtractor(Protocol):
    async def parse(
        self,
        text: str,
        history: ParsedRequirement | None = None,
        *,
        context: PlanningContext | None = None,
    ) -> ParsedRequirement: ...


_OFF_TOPIC_FIRST = "我专注旅行规划。如果你要出行，告诉我目的地和日期，我来帮你安排。"
_OFF_TOPIC_LATER = "我是旅行规划助手，只处理与出行、行程相关的问题。需要我帮你规划一段行程吗？"


def _reply(parsed: ParsedRequirement, trip: Trip | None, previous_off_topic: bool) -> str:
    if parsed.intent == "off_topic":
        return _OFF_TOPIC_LATER if previous_off_topic else _OFF_TOPIC_FIRST
    if parsed.intent == "inquiry":
        return "我专注旅行规划。如果你想去，告诉我目的地和日期，我可以帮你排一段行程。"
    if trip is not None and trip.status == TripStatus.PLANNING:
        return "好的，已收到需求，正在为你生成行程…"
    if parsed.missing_required:
        prompts = {
            "revision.scope": "请明确要修改哪一天全天或哪个时段（上午、下午、晚上），范围外安排和酒店默认保留。",
            "destination.city": "想去哪个城市？",
            "date_range.start": "打算什么时候出发、玩几天？",
            "date_range.end": "打算什么时候出发、玩几天？",
            "date_range": "打算什么时候出发、玩几天？",
        }
        questions = list(
            dict.fromkeys(prompts.get(key, "请补充行程信息。") for key in parsed.missing_required)
        )
        return "\n".join(f"{index}. {question}" for index, question in enumerate(questions, 1))
    optional = []
    if not parsed.travelers:
        optional.append("几个人一起？")
    if not parsed.preferences.interests:
        optional.append("有没有特别喜欢的类型（美食 / 文化 / 自然）？")
    if optional:
        return (
            "\n".join(f"{index}. {question}" for index, question in enumerate(optional, 1))
            + "\n\n也可以直接回我「生成」，我按常规安排。"
        )
    summary = []
    if parsed.destination:
        summary.append(f"目的地 {parsed.destination.city}")
    if parsed.date_range:
        summary.append(
            f"{parsed.date_range.start_date} 至 {parsed.date_range.end_date}（{parsed.date_range.num_days} 天）"
        )
    if parsed.preferences.interests:
        summary.append(f"偏好 {'、'.join(parsed.preferences.interests)}")
    summary.append(f"预算 {parsed.preferences.budget_level}")
    if parsed.travelers:
        summary.append(f"同行 {'、'.join(parsed.travelers)}")
    return f"帮你确认一下：{'，'.join(summary)}。没问题就回我「可以」或「生成」，要改也直接说。"


class SubmitConversationTurnUseCase:
    def __init__(
        self,
        conversations: TurnConversations,
        trips: TurnTrips,
        extractor: TurnExtractor,
        generation,
        planning=None,
    ) -> None:
        self.conversations = conversations
        self.trips = trips
        self.extractor = extractor
        self.generation = generation
        self.planning = planning

    async def submit(
        self, conversation_id: UUID, user_id: UUID, message_id: UUID, text: str
    ) -> TurnResult:
        if self.planning is not None:
            return await self.planning.submit(conversation_id, user_id, message_id, text)
        if not text.strip() or len(text) > 4000:
            raise ValueError("text must contain 1 to 4000 characters")
        owned = await self.conversations.get_with_messages(conversation_id, user_id)
        if owned is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        _, messages, _ = owned
        trip = await self.trips.get_by_conversation_id(conversation_id, user_id)
        if trip is not None and (
            trip.conversation_id != conversation_id or trip.user_id != user_id
        ):
            raise ConversationNotFoundError("trip not found or not owned")
        existing = next((m for m in messages if m.id == message_id), None)
        if (
            existing is None
            and trip is not None
            and trip.status == TripStatus.PLANNING
            and not any(m.type == MessageType.GENERATION_FAILED for m in messages)
        ):
            raise ConversationMessageConflictError("generation is already in progress")
        if existing is not None and (
            existing.role != MessageRole.USER
            or existing.type is not None
            or existing.content != text
        ):
            raise ConversationMessageConflictError("message ID belongs to another turn")
        user_message = existing or Message(
            id=message_id, conversation_id=conversation_id, role=MessageRole.USER, content=text
        )
        if existing is None:
            saved = await self.conversations.append_message_once(
                conversation_id, user_id, user_message
            )
            if saved is None:
                raise ConversationNotFoundError("conversation not found or not owned")
            if saved.content != text or saved.role != MessageRole.USER or saved.type is not None:
                raise ConversationMessageConflictError("message ID belongs to another turn")
            user_message = saved
        context = build_planning_context(messages, conversation_id, message_id, text, trip=trip)
        span = trace.get_current_span()
        for name, value in {
            "history_used": context.history_used,
            "message_count": context.message_count,
            "trip_included": context.trip_included,
            "truncated": context.truncated,
            "character_count": context.character_count,
            "redaction_count": context.redaction_count,
        }.items():
            span.set_attribute(f"tripilot.context.{name}", value)
        parsed = await self.extractor.parse(text, context=context)
        validate_parsed_requirement(parsed)
        context = with_requirement(context, parsed)
        span.set_attribute("tripilot.context.redaction_count", context.redaction_count)
        assistant_id = uuid5(message_id, "assistant")
        prior_assistant = next((m for m in messages if m.id == assistant_id), None)
        if prior_assistant is not None:
            return TurnResult(parsed, user_message, prior_assistant, trip)
        has_failure = any(m.type == MessageType.GENERATION_FAILED for m in messages)
        should_generate = (
            parsed.intent == "planning"
            and parsed.is_complete
            and (
                parsed.action == "confirm"
                or (
                    trip is not None
                    and (trip.status == TripStatus.GENERATED or has_failure)
                    and parsed.action in ("supplement", "revise")
                )
            )
        )
        if should_generate:
            if self.generation is None:
                raise RuntimeError("generation is not configured")
            destination, date_range, preferences = parsed.to_create_params()
            trip, _ = await self.generation.create_trip(
                user_id,
                destination,
                date_range,
                preferences,
                conversation_id,
                context=context,
            )
        last_assistant = next(
            (m for m in reversed(messages) if m.role == MessageRole.ASSISTANT and m.type is None),
            None,
        )
        previous_off_topic = last_assistant is not None and last_assistant.content in (
            _OFF_TOPIC_FIRST,
            _OFF_TOPIC_LATER,
        )
        assistant = Message(
            id=assistant_id,
            conversation_id=conversation_id,
            role=MessageRole.ASSISTANT,
            content=_reply(parsed, trip, previous_off_topic),
        )
        saved_assistant = await self.conversations.append_message_once(
            conversation_id, user_id, assistant
        )
        if saved_assistant is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        return TurnResult(parsed, user_message, saved_assistant, trip)

    async def retry_generation(self, conversation_id: UUID, user_id: UUID, operation_id: UUID | None = None, source_run_id: UUID | None = None) -> Trip:
        if self.planning is not None:
            if operation_id is None:
                raise ValueError("operation_id is required")
            return await self.planning.retry_generation(conversation_id, user_id, operation_id, source_run_id=source_run_id)
        owned = await self.conversations.get_with_messages(conversation_id, user_id)
        if owned is None:
            raise ConversationNotFoundError("conversation not found or not owned")
        _, messages, _ = owned
        trip = await self.trips.get_by_conversation_id(conversation_id, user_id)
        if trip is None or trip.conversation_id != conversation_id or trip.user_id != user_id:
            raise ConversationNotFoundError("trip not found or not owned")
        if trip.status != TripStatus.PLANNING:
            raise ConversationMessageConflictError("trip is not awaiting a retry")
        if not any(m.type == MessageType.GENERATION_FAILED for m in messages):
            raise ConversationMessageConflictError("generation has not failed")
        latest = next(
            (m for m in reversed(messages) if m.role == MessageRole.USER and m.type is None), None
        )
        if latest is None:
            raise ConversationMessageConflictError("no planning turn to retry")
        context = build_planning_context(
            messages, conversation_id, latest.id, latest.content, trip=trip
        )
        parsed = await self.extractor.parse(latest.content, context=context)
        validate_parsed_requirement(parsed)
        if not parsed.is_complete:
            raise ConversationMessageConflictError("requirements are incomplete")
        context = with_requirement(context, parsed)
        if self.generation is None:
            raise RuntimeError("generation is not configured")
        destination, date_range, preferences = parsed.to_create_params()
        regenerated, _ = await self.generation.create_trip(
            user_id, destination, date_range, preferences, conversation_id, context=context
        )
        return regenerated
