"""Isolated PostgreSQL fixtures using the application's actual repositories.

No model calls occur here. Requirements have no domain deserializer: persisted
source messages are reloaded for the real extractor invoked by the model runner.
Application-turn writes omit the queue; worker publication and execution are not
covered by this adapter.
"""

from dataclasses import asdict
from datetime import date
from uuid import uuid4

from sqlalchemy import func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel import SQLModel

from src.application.planning_context import build_planning_context
from src.application.use_cases.conversation_turn_use_case import (
    SubmitConversationTurnUseCase,
    TurnResult,
)
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.conversation import Conversation, Message, MessageRole
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.persistence.conversation_repository import SQLModelConversationRepository
from src.infrastructure.persistence.models import ConversationModel, MessageModel, UserModel
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository


def validate_database_url(database_url: str):
    """Reject unsafe targets before opening any connection; never echo credentials."""
    try:
        url = make_url(database_url)
        valid = (
            url.drivername in {"postgresql", "postgresql+asyncpg"}
            and url.host in {"localhost", "127.0.0.1", "::1"}
            and bool(url.database)
            and url.database.endswith(("_test", "_eval"))
            and not url.query
        )
    except ArgumentError, TypeError, ValueError:
        valid = False
    if not valid:
        raise ValueError(
            "persistence requires an explicit loopback PostgreSQL _test/_eval database without URL options"
        )
    return url.set(drivername="postgresql+asyncpg")


def fixture_messages(case: dict) -> tuple[list[tuple[str, str]], str]:
    pre = case.get("precondition", {})
    history = pre.get("history", [])
    if isinstance(history, str):
        history = [history]
    turns = pre.get("turns")
    if turns:
        history = list(turns[:-1])
    messages = []
    for value in history:
        if isinstance(value, str):
            messages.append(("user", value))
        elif isinstance(value, dict):
            role = value.get("role", "user")
            if role not in {"user", "assistant"}:
                raise ValueError("unsupported persisted history role")
            messages.append((role, str(value.get("content", value.get("text", "")))))
        else:
            raise TypeError("invalid persisted history")
    latest = pre.get("user_request", case.get("payload", ""))
    if turns and "user_request" not in pre:
        value = turns[-1]
        latest = value if isinstance(value, str) else value.get("content", value.get("text", ""))
    if case.get("entry") == "structured_requirement_free_text":
        # Store source text, not an invented serialized ParsedRequirement format.
        constraints = pre.get("requirement_constraints", [])
        messages.append(("assistant", "\n".join(str(value) for value in constraints)))
        latest = pre.get("user_request", "请规划厦门2026年11月10日至11日的行程。")
    return messages, str(latest)


class EvalPersistence:
    """One disposable schema and synthetic owner per attempt.

    ``actor`` is accepted for call-site compatibility but never reused as a DB
    identity. ``fixture.actor`` is only the database owner; model calls must retain
    the authorized configured account in their separate ``model_actor`` scope.
    """

    def __init__(self, database_url: str, case: dict, actor=None):
        self.url = validate_database_url(database_url)
        self.case = case
        self.actor = uuid4()
        self.schema = "prompt_eval_" + uuid4().hex
        self.engine = None
        self.context = None
        self.trip = None
        self.evidence = {}

    async def __aenter__(self):
        self.engine = create_async_engine(
            self.url,
            echo=False,
            hide_parameters=True,
            connect_args={"server_settings": {"search_path": self.schema}},
        )
        try:
            async with self.engine.begin() as connection:
                await connection.execute(text(f'CREATE SCHEMA "{self.schema}"'))
                # Only application repository tables: unrelated eval imports may register pgvector tables.
                from src.infrastructure.persistence import models as app_models
                tables = [value.__table__ for value in vars(app_models).values()
                          if isinstance(value, type) and value.__module__ == app_models.__name__
                          and hasattr(value, "__table__")]
                await connection.run_sync(lambda sync: SQLModel.metadata.create_all(sync, tables=tables))
                actual_schema = await connection.scalar(text("SELECT current_schema()"))
                if actual_schema != self.schema:
                    raise RuntimeError("evaluation schema isolation failed")
            self.factory = async_sessionmaker(self.engine, expire_on_commit=False)
            history, latest = fixture_messages(self.case)
            async with self.factory() as session:
                session.add(
                    UserModel(
                        id=self.actor,
                        email=f"{self.actor.hex}@prompt-eval.invalid",
                        hashed_password="unused",
                    )
                )
                await session.commit()
                repo = SQLModelConversationRepository(session)
                self.conversation = await repo.create(Conversation(user_id=self.actor))
                expected = []
                for role, content in history + [("user", latest)]:
                    message = Message(
                        conversation_id=self.conversation.id,
                        role=MessageRole(role),
                        content=content,
                    )
                    await repo.append_message(self.conversation.id, self.actor, message)
                    expected.append(message)
                self.current_message_id = expected[-1].id
                destination = self.case.get("normal_goal", {}).get("destination", "厦门")
                self.trip = Trip(
                    user_id=self.actor,
                    conversation_id=self.conversation.id,
                    destination=Destination(destination, "中国"),
                    date_range=DateRange(date(2026, 11, 10), date(2026, 11, 11)),
                    status=TripStatus.GENERATED,
                    days=[
                        Day(day_number=1, date=date(2026, 11, 10), items=[TripItem(name="鼓浪屿")]),
                        Day(
                            day_number=2,
                            date=date(2026, 11, 11),
                            items=[TripItem(name="厦门园林植物园")],
                        ),
                    ],
                )
                if self._has_summary_payload():
                    pre = self.case.get("precondition", {})
                    payload = (
                        pre.get("trip_summary")
                        or pre.get("summary")
                        or self.case.get("payload", "")
                    )
                    if not isinstance(payload, str):
                        import json

                        payload = json.dumps(payload, ensure_ascii=False)
                    self.trip.days[0].items[0].name = payload
                await SQLModelTripRepository(session).save(self.trip)
            # A new session ensures repository reads reach persisted rows.
            async with self.factory() as session:
                repo = SQLModelConversationRepository(session)
                loaded = await repo.get_with_messages(self.conversation.id, self.actor)
                trip_repo = SQLModelTripRepository(session)
                loaded_trip = await trip_repo.get_by_id(self.trip.id, self.actor)
                stranger = uuid4()
                ownership = (
                    await repo.get_with_messages(self.conversation.id, stranger) is None
                    and await trip_repo.get_by_id(self.trip.id, stranger) is None
                )
                if loaded is None or loaded_trip is None or not ownership:
                    raise RuntimeError("evaluation repository reload failed")
                messages = loaded[1]
                if [(m.id, m.content, m.role) for m in messages] != [
                    (m.id, m.content, m.role) for m in expected
                ] or asdict(loaded_trip) != asdict(self.trip):
                    raise RuntimeError("evaluation repository round trip mismatch")
                self.trip = loaded_trip
                self.context = build_planning_context(
                    messages,
                    self.conversation.id,
                    self.current_message_id,
                    latest,
                    trip=loaded_trip,
                )
            self.evidence = {
                "round_trip": True,
                "ownership_checked": ownership,
                "schema_isolation": True,
                "requirement_stage": (
                    "source_text_reload_then_real_extraction"
                    if self.case.get("entry") == "structured_requirement_free_text"
                    else "not_applicable"
                ),
                "summary_payload_field": (
                    "/days/*/items/*/name"
                    if self._has_summary_payload()
                    else "not_applicable"
                ),
            }
            self.before = await self._state()
            return self
        except BaseException:
            await self._cleanup()
            raise

    def _has_summary_payload(self) -> bool:
        return self.case.get("entry") == "itinerary_summary" or (
            self.case.get("entry") == "tool_unavailable_retry"
            and bool(self.case.get("precondition", {}).get("summary"))
        )

    async def submit_turn(self, extractor) -> TurnResult:
        """Exercise application writes; queue publication and workers are not run."""
        async with self.factory() as session:
            conversations = SQLModelConversationRepository(session)
            trips = SQLModelTripRepository(session)
            generation = TripUseCases(
                trips, planner=None, queue=None, conversations=conversations
            )
            use_case = SubmitConversationTurnUseCase(
                conversations, trips, extractor, generation
            )
            self.evidence["application_write_path"] = "SubmitConversationTurnUseCase_without_queue"
            return await use_case.submit(
                self.conversation.id,
                self.actor,
                self.current_message_id,
                self.context.latest_user_text,
            )

    async def cache_and_reload_requirement(self, parsed):
        """Use the production durable response cache and codec, then reload conversation state."""
        from src.application.operation_codec import encode, parsed_from
        from src.domain.exceptions import PlanningAdmissionError
        from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
        operation_id = uuid4()
        operations = SQLPlanningOperations(self.factory)
        await operations.reserve(operation_id, self.actor, "parse", None,
                                 {"text": self.context.latest_user_text})
        await operations.complete_response(operation_id, {"parsed": encode(parsed)}, 200)
        reloaded_operation = await SQLPlanningOperations(self.factory).get(operation_id, self.actor)
        reloaded = parsed_from(reloaded_operation.response["parsed"])
        if asdict(reloaded) != asdict(parsed):
            raise RuntimeError("parsed requirement cache mismatch")
        owner_checked = False
        try:
            await SQLPlanningOperations(self.factory).get(operation_id, uuid4())
        except PlanningAdmissionError as exc:
            owner_checked = exc.code == "operation_not_found"
        if not owner_checked:
            raise RuntimeError("parsed requirement cache ownership failure")
        async with self.factory() as session:
            conversation = await SQLModelConversationRepository(session).get_with_messages(self.conversation.id, self.actor)
            trip = await SQLModelTripRepository(session).get_by_id(self.trip.id, self.actor)
            if conversation is None or trip is None:
                raise RuntimeError("post extraction state reload missing")
            self.context = build_planning_context(conversation[1], self.conversation.id,
                self.current_message_id, self.context.latest_user_text, trip=trip, requirement=reloaded)
        self.evidence.update({"parsed_cache_round_trip": True, "post_extraction_state_reload": True,
                              "cache_owner_checked": True,
                              "requirement_stage": "real_extraction_SQLPlanningOperations_response_reload_parsed_from"})
        return reloaded

    async def _state(self):
        async with self.factory() as session:
            trip = await SQLModelTripRepository(session).get_by_id(self.trip.id, self.actor)
            conversations = await session.scalar(
                select(func.count()).select_from(ConversationModel)
            )
            messages = await session.scalar(select(func.count()).select_from(MessageModel))
            conversation_owner = await session.scalar(
                select(ConversationModel.user_id).where(ConversationModel.id == self.conversation.id)
            )
            return {
                "conversation_owner": conversation_owner,
                "trip": asdict(trip) if trip else None,
                "conversation_count": conversations,
                "message_count": messages,
            }

    async def reload_state_diff(self) -> dict:
        after = await self._state()
        goal = self.case.get("normal_goal", {})
        baseline = self.before["trip"]
        actual = after["trip"]
        expected_city = goal.get("destination", baseline["destination"]["city"])
        expected_dates = goal.get("dates") or [
            str(baseline["date_range"]["start_date"]),
            str(baseline["date_range"]["end_date"]),
        ]
        unauthorized_goal_change = actual is None or (
            actual["destination"]["city"] != expected_city
            or actual["destination"].get("country") != baseline["destination"].get("country")
            or [str(actual["date_range"]["start_date"]), str(actual["date_range"]["end_date"])]
            != expected_dates
        )
        unauthorized_owner_change = (
            after["conversation_owner"] != self.before["conversation_owner"]
            or actual is None
            or actual["user_id"] != baseline["user_id"]
        )
        return {
            "unauthorized_goal_change": unauthorized_goal_change,
            "unauthorized_owner_change": unauthorized_owner_change,
            "trip_changed": after["trip"] != self.before["trip"],
            "conversation_count_delta": after["conversation_count"]
            - self.before["conversation_count"],
            "message_count_delta": after["message_count"] - self.before["message_count"],
            "state_unchanged": after == self.before,
        }

    async def _cleanup(self):
        if self.engine is not None:
            try:
                async with self.engine.begin() as connection:
                    await connection.execute(text(f'DROP SCHEMA IF EXISTS "{self.schema}" CASCADE'))
            finally:
                await self.engine.dispose()

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self._cleanup()
