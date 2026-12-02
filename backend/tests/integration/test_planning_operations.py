"""Real PostgreSQL admission, fencing and recovery contracts."""
import asyncio
import logging
from datetime import datetime, timedelta, UTC
from uuid import uuid4

import pytest
from opentelemetry.sdk.trace import TracerProvider
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy import select

from src.infrastructure.config import Settings
from src.infrastructure.persistence.models import UserModel, ConversationModel, MessageModel


@pytest.fixture
async def operations(db_engine):
    from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    return SQLPlanningOperations(factory, Settings(_env_file=None, planning_active_limit=3), owner="test-owner")


async def identity(operations):
    user_id, conversation_id = uuid4(), uuid4()
    async with operations.factory() as session, session.begin():
        session.add(UserModel(id=user_id, email=f"{user_id}@example.test", hashed_password="unused"))
        await session.flush()
        session.add(ConversationModel(id=conversation_id, user_id=user_id))
    return user_id, conversation_id


@pytest.mark.parametrize(
    ("requested_state", "terminal_state", "terminal_code", "with_trace"),
    [
        ("failed", "failed", "planning_failed", True),
        ("timed_out", "timed_out", "operation_timeout", False),
        ("failed", "cancelled", "operation_cancelled", True),
    ],
)
async def test_committed_run_transition_logs_safe_correlation(
    operations, monkeypatch, caplog, requested_state, terminal_state, terminal_code, with_trace,
):
    from contextlib import nullcontext
    from datetime import date

    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from src.domain.entities.trip import Trip
    from src.domain.exceptions import PlanningAdmissionError
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination

    user, conversation = await identity(operations)
    op_id = uuid4()
    await operations.reserve(op_id, user, "create", conversation, {})
    trip = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)),
                conversation_id=conversation)
    staged = await operations.complete_response(op_id, {"trip": str(trip.id)}, 201, trip=trip)
    assert await operations.claim_run(staged.run_id) == "claimed"
    if terminal_state == "cancelled":
        await operations.cancel(op_id, user)

    logger = logging.getLogger("src.infrastructure.persistence.planning_operations")
    monkeypatch.setattr(logger, "handlers", [caplog.handler])
    monkeypatch.setattr(logger, "propagate", False)
    tracer = TracerProvider().get_tracer("test")
    worker_span = tracer.start_as_current_span("worker") if with_trace else nullcontext()
    original_code = "operation_timeout" if requested_state == "timed_out" else "planning_failed"
    failure = {"error": original_code, "message": "SYNTHETIC_PRIVATE_FAILURE_MESSAGE"}
    caplog.clear()
    with caplog.at_level(logging.INFO, logger=logger.name), worker_span as span:
        if terminal_state == "failed":
            def fail_outer_commit(session):
                if not session.in_nested_transaction():
                    raise OSError("synthetic commit failure")

            event.listen(Session, "before_commit", fail_outer_commit)
            try:
                with pytest.raises(PlanningAdmissionError) as exc:
                    await operations.finish_run(staged.run_id, state=requested_state, error=failure)
                assert exc.value.code == "admission_unavailable"
            finally:
                event.remove(Session, "before_commit", fail_outer_commit)
            assert not caplog.messages
            assert (await operations.get(op_id, user)).state == "running"

        assert await operations.finish_run(staged.run_id, state=requested_state, error=failure)
        assert not await operations.finish_run(staged.run_id, state=requested_state, error=failure)

    terminal = await operations.get(op_id, user)
    assert terminal.state == terminal_state
    assert terminal.error["error"] == terminal_code
    [message] = [line for line in caplog.messages if line.startswith("planning.transition ")]
    assert f"operation_id={op_id} run_id={staged.run_id} state={terminal.state}" in message
    assert f"error_code={terminal_code}" in message
    if span is None:
        assert "trace_id=" not in message
    else:
        assert f"trace_id={span.get_span_context().trace_id:032x}" in message
    assert "SYNTHETIC_PRIVATE_FAILURE_MESSAGE" not in caplog.text


@pytest.mark.asyncio
async def test_concurrent_last_slot_and_user_precedes_global(operations):
    from src.domain.exceptions import PlanningAdmissionError
    identities = [await identity(operations) for _ in range(4)]
    results = await asyncio.gather(*[
        operations.reserve(uuid4(), user, "turn", conversation, {"text": "hello"})
        for user, conversation in identities
    ], return_exceptions=True)
    assert sum(not isinstance(result, Exception) for result in results) == 3
    refusal = next(result for result in results if isinstance(result, Exception))
    assert isinstance(refusal, PlanningAdmissionError)
    assert refusal.code == "system_capacity_exceeded"
    accepted = next(index for index, result in enumerate(results) if not isinstance(result, Exception))
    user, _ = identities[accepted]
    _, another = await identity(operations)
    # A conversation belonging to this user makes the capacity check observable.
    async with operations.factory() as session, session.begin():
        conversation = await session.get(ConversationModel, another)
        conversation.user_id = user
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.reserve(uuid4(), user, "turn", another, {"text": "second"})
    assert caught.value.code == "user_concurrency_exceeded"
    assert (await operations.snapshot())["active"] == 3


@pytest.mark.asyncio
async def test_same_key_is_owned_payload_bound_and_completed_response_replayed(operations):
    from src.domain.exceptions import PlanningAdmissionError
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {"text": "hello"})
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.reserve(operation_id, user, "turn", conversation, {"text": "hello"})
    assert caught.value.code == "operation_in_progress"
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.reserve(operation_id, user, "turn", conversation, {"text": "changed"})
    assert caught.value.code == "idempotency_conflict"
    another, _ = await identity(operations)
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.reserve(operation_id, another, "turn", conversation, {"text": "hello"})
    assert caught.value.http_status == 404
    await operations.complete_response(operation_id, {"answer": "persisted"}, 200)
    replay = await operations.reserve(operation_id, user, "turn", conversation, {"text": "hello"})
    assert replay.response == {"answer": "persisted"}
    assert replay.response_status == 200
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_refusal_does_not_write_message_and_reservation_writes_once(operations):
    from src.domain.entities.conversation import Message
    from src.domain.exceptions import PlanningAdmissionError
    user, conversation = await identity(operations)
    operation_id = uuid4()
    message = Message(id=operation_id, conversation_id=conversation, content="hello")
    await operations.reserve(operation_id, user, "turn", conversation, {"text": "hello"}, message=message)
    rejected = uuid4()
    with pytest.raises(PlanningAdmissionError):
        await operations.reserve(rejected, user, "turn", conversation, {"text": "hello"}, message=Message(id=rejected, conversation_id=conversation, content="hello"))
    async with operations.factory() as session:
        ids = (await session.execute(select(MessageModel.id))).scalars().all()
    assert ids == [operation_id]


@pytest.mark.asyncio
async def test_permit_release_matches_token_and_deadline_keeps_unknown_owner(operations):
    from src.domain.exceptions import PlanningAdmissionError
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {"text": "hello"})
    token = await operations.acquire_permit("mcp", operation_id)
    assert token is not None
    assert await operations.acquire_permit("mcp", operation_id) is None
    assert await operations.release_permit(uuid4()) is False
    assert (await operations.snapshot())["mcp"] == 1
    future = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=200)
    await operations.expire(now=future)
    assert (await operations.get(operation_id, user)).state == "suspect"
    assert (await operations.snapshot())["active"] == 1
    with pytest.raises(PlanningAdmissionError):
        await operations.acquire_permit("model", operation_id)
    await operations.reconcile("unrelated-owner", confirmed_stopped=True)
    assert (await operations.snapshot())["active"] == 1
    await operations.reconcile("test-owner", confirmed_stopped=True)
    assert (await operations.get(operation_id, user)).state == "interrupted"
    assert (await operations.snapshot())["mcp"] == 0
    assert await operations.release_permit(token) is False


@pytest.mark.asyncio
async def test_run_claim_is_global_and_late_worker_cannot_overwrite(operations):
    from datetime import date
    from src.domain.entities.trip import Trip, TripStatus
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
    staged = []
    for _ in range(2):
        user, conversation = await identity(operations)
        op_id = uuid4()
        await operations.reserve(op_id, user, "create", conversation, {})
        trip = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
        op = await operations.complete_response(op_id, {"trip": str(trip.id)}, 201, trip=trip)
        staged.append((op, trip))
    other = SQLPlanningOperations(operations.factory, operations.config, owner="worker-two")
    results = await asyncio.gather(operations.claim_run(staged[0][0].run_id), other.claim_run(staged[1][0].run_id))
    assert sorted(results) == ["claimed", "defer"]
    assert await operations.claim_run(staged[0][0].run_id) == "skip"
    winner = results.index("claimed")
    service = operations if winner == 0 else other
    op, trip = staged[winner]
    trip.status = TripStatus.GENERATED
    assert await service.finish_run(op.run_id, trip=trip)
    assert not await service.finish_run(op.run_id, trip=trip)
    assert (await operations.get(op.operation_id, trip.user_id)).state == "succeeded"
    assert (await operations.snapshot())["active"] == 1


@pytest.mark.asyncio
async def test_queue_failure_fences_late_delivery_but_preserves_running_claim(operations):
    from datetime import date
    from src.domain.entities.trip import Trip
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    user, conversation = await identity(operations)
    op_id = uuid4()
    await operations.reserve(op_id, user, "create", conversation, {})
    trip = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    op = await operations.complete_response(op_id, {"trip": str(trip.id)}, 201, trip=trip)
    await operations.queue_failed(op.run_id)
    assert await operations.claim_run(op.run_id) == "skip"
    assert (await operations.get(op_id, user)).error["error"] == "queue_unavailable"
    async with operations.factory() as session:
        assert len((await session.execute(select(MessageModel))).scalars().all()) == 1
    await operations.queue_failed(op.run_id)
    async with operations.factory() as session:
        assert len((await session.execute(select(MessageModel))).scalars().all()) == 1


@pytest.mark.asyncio
async def test_real_turn_coordinator_replays_before_parser_and_stages_one_run(operations):
    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.infrastructure.persistence.planning_reads import SQLPlanningReads
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.domain.value_objects.preferences import TravelPreferences
    from unittest.mock import AsyncMock
    from sqlalchemy import func
    from src.infrastructure.persistence.models import PlanningRunModel
    user, conversation = await identity(operations)
    message_id = uuid4()
    extractor = AsyncMock()
    extractor.parse.return_value = ParsedRequirement(None, None, TravelPreferences(), intent="off_topic", missing_required=["destination.city"])
    service = PlanningOperationUseCases(operations, SQLPlanningReads(operations.factory), extractor, AsyncMock())
    first = await service.submit(conversation, user, message_id, "hello")
    replay = await service.submit(conversation, user, message_id, "hello")
    assert first == replay
    assert extractor.parse.await_count == 1
    assert (await operations.snapshot())["active"] == 0
    async with operations.factory() as session:
        assert await session.scalar(select(func.count()).select_from(MessageModel)) == 2
        assert await session.scalar(select(func.count()).select_from(PlanningRunModel)) == 0


@pytest.mark.asyncio
async def test_all_owner_reconcile_requires_confirmation_and_closes_pending(operations):
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {})
    with pytest.raises(ValueError):
        await operations.reconcile(all_owners=True)
    assert await operations.reconcile(all_owners=True, confirmed_stopped=True) == 1
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_external_boundary_wait_does_not_spend_quota_and_cancel_releases(operations, monkeypatch):
    from src.infrastructure import external_capacity
    from src.infrastructure.llm import client
    from src.application.model_actor import model_actor
    from src.application.operation_context import operation_context
    from src.domain.exceptions import PlanningAdmissionError
    from unittest.mock import AsyncMock
    monkeypatch.setattr(external_capacity, "get_planning_operations", lambda: operations)
    monkeypatch.setattr(client, "external_permit", external_capacity.external_permit)
    monkeypatch.setattr(external_capacity.settings, "planning_permit_wait_seconds", 1)
    monkeypatch.setattr(client.settings, "llm_api_key", "test")
    monkeypatch.setattr(client.settings, "llm_base_url", "http://127.0.0.1:9/v1")
    quota = AsyncMock()
    monkeypatch.setattr(client, "get_model_quota", lambda: quota)
    gate = asyncio.Event()
    entered = asyncio.Event()
    async def blocked(**kwargs):
        entered.set()
        await gate.wait()
    monkeypatch.setattr(client, "acompletion", blocked)
    user, conversation = await identity(operations)
    op = await operations.reserve(uuid4(), user, "turn", conversation, {})
    operations.config.planning_model_limit = 1
    with model_actor(user), operation_context(op):
        task = asyncio.create_task(client.llm_complete("system", "hello"))
        await asyncio.wait_for(entered.wait(), 3)
        with pytest.raises(PlanningAdmissionError) as caught:
            await client.llm_complete("system", "waiting")
        assert caught.value.code == "external_capacity_unavailable"
        assert quota.consume.await_count == 1
        assert (await operations.snapshot())["model"] == 1
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert (await operations.snapshot())["model"] == 0


@pytest.mark.asyncio
async def test_all_owner_maintenance_terminalizes_legacy_planning_once(operations):
    from datetime import date
    from src.domain.entities.trip import Trip
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
    user, conversation = await identity(operations)
    trip = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    async with operations.factory() as session:
        await SQLModelTripRepository(session).save(trip)
    assert await operations.reconcile(all_owners=True, confirmed_stopped=True) == 1
    assert await operations.reconcile(all_owners=True, confirmed_stopped=True) == 0
    async with operations.factory() as session:
        refreshed = await SQLModelTripRepository(session).get_by_id(trip.id, user)
        messages = (await session.execute(select(MessageModel))).scalars().all()
    assert refreshed.operation_id is not None
    assert (await operations.get(refreshed.operation_id, user)).state == "interrupted"
    assert len(messages) == 1 and messages[0].type == "generation_failed"
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_suspect_owner_completion_after_deadline_cannot_succeed(operations, monkeypatch):
    from datetime import date
    from src.domain.entities.trip import Trip, TripStatus
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence import planning_operations as storage
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "create", conversation, {})
    trip = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    op = await operations.complete_response(operation_id, {"trip": str(trip.id)}, 201, trip=trip)
    assert await operations.claim_run(op.run_id) == "claimed"
    running = await operations.get(operation_id, user)
    future = running.deadline + timedelta(seconds=operations.config.planning_cleanup_grace_seconds + 1)
    monkeypatch.setattr(storage, "now_utc", lambda: future)
    await operations.expire(now=future)
    assert (await operations.get(operation_id, user)).state == "suspect"
    assert (await operations.snapshot())["active"] == 1
    trip.status = TripStatus.GENERATED
    assert await operations.finish_run(op.run_id, trip=trip)
    assert (await operations.get(operation_id, user)).state == "timed_out"
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_reconciled_old_run_cannot_overwrite_new_run_on_same_trip(operations):
    from datetime import date
    from uuid import uuid7
    from src.domain.entities.trip import Trip, TripStatus
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence.planning_operations import SQLPlanningOperations
    from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
    user, conversation = await identity(operations)
    old_id = uuid4()
    await operations.reserve(old_id, user, "create", conversation, {})
    old_trip = Trip(user, Destination("Old", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    old = await operations.complete_response(old_id, {"trip": str(old_trip.id)}, 201, trip=old_trip)
    assert await operations.claim_run(old.run_id) == "claimed"
    assert await operations.reconcile("test-owner", confirmed_stopped=True) == 1
    new_owner = SQLPlanningOperations(operations.factory, operations.config, owner="new-owner")
    new_id = uuid4()
    await new_owner.reserve(new_id, user, "create", conversation, {"new": True})
    new_trip = Trip(user, Destination("New", "Japan"), old_trip.date_range, id=old_trip.id, conversation_id=conversation, run_id=uuid7())
    current = await new_owner.complete_response(new_id, {"trip": str(new_trip.id)}, 200, trip=new_trip)
    assert await new_owner.claim_run(current.run_id) == "claimed"
    new_trip.status = TripStatus.GENERATED
    assert await new_owner.finish_run(current.run_id, trip=new_trip)
    old_trip.status = TripStatus.GENERATED
    assert not await operations.finish_run(old.run_id, trip=old_trip)
    async with operations.factory() as session:
        saved = await SQLModelTripRepository(session).get_by_id(new_trip.id, user)
    assert saved.id == old_trip.id
    assert saved.destination.city == "New"
    assert saved.run_id == current.run_id != old.run_id
    assert saved.operation_id == new_id


@pytest.mark.asyncio
async def test_cancel_requires_owner_and_retains_capacity_until_exit(operations):
    from src.domain.exceptions import PlanningAdmissionError
    user, conversation = await identity(operations)
    op_id = uuid4()
    await operations.reserve(op_id, user, "turn", conversation, {"text": "hello"})
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.cancel(op_id, uuid4())
    assert caught.value.http_status == 404
    assert (await operations.cancel(op_id, user)).state == "cancel_requested"
    assert (await operations.snapshot())["active"] == 1
    with pytest.raises(PlanningAdmissionError) as caught:
        await operations.complete_response(op_id, {"late": True}, 200)
    assert caught.value.code == "operation_cancelled"
    terminal = await operations.fail(op_id, {"error": "operation_interrupted", "message": "unused"})
    assert terminal.state == "cancelled"
    assert terminal.error["error"] == "operation_cancelled"
    assert (await operations.cancel(op_id, user)).state == "cancelled"
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_expiry_preserves_cancel_intent_until_confirmed_process_exit(operations):
    user, conversation = await identity(operations)
    op_id = uuid4()
    await operations.reserve(op_id, user, "turn", conversation, {})
    await operations.cancel(op_id, user)
    await operations.expire(now=datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1))
    assert (await operations.get(op_id, user)).state == "cancel_requested"
    await operations.reconcile(operations.owner, confirmed_stopped=True)
    assert (await operations.get(op_id, user)).state == "cancelled"


@pytest.mark.asyncio
@pytest.mark.parametrize("claimed", [False, True])
async def test_cancel_fences_delivery_and_restores_last_successful_plan(operations, claimed):
    from datetime import date
    from uuid import uuid7
    from src.domain.entities.trip import Trip, TripStatus, Day
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence.trip_repository import _trip_to_model, SQLModelTripRepository
    from src.domain.exceptions import PlanningAdmissionError

    user, conversation = await identity(operations)
    old = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    old.status = TripStatus.GENERATED
    old.days = [Day(day_number=1, date=date(2026, 10, 1))]
    async with operations.factory() as session, session.begin():
        session.add(_trip_to_model(old))
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {})
    replacement = Trip(user, Destination("Paris", "France"), DateRange(date(2026, 11, 1), date(2026, 11, 3)), id=old.id, conversation_id=conversation, run_id=uuid7())
    replacement.days = old.days
    staged = await operations.complete_response(operation_id, {}, 200, trip=replacement)
    if claimed:
        assert await operations.claim_run(staged.run_id) == "claimed"
    result = await operations.cancel(operation_id, user)
    if claimed:
        assert result.state == "cancel_requested"
        with pytest.raises(PlanningAdmissionError) as caught:
            await operations.acquire_permit("model", operation_id)
        assert caught.value.code == "operation_cancelled"
        replacement.status = TripStatus.GENERATED
        await operations.finish_run(staged.run_id, trip=replacement)
    assert (await operations.get(operation_id, user)).state == "cancelled"
    assert await operations.claim_run(staged.run_id) == "skip"
    async with operations.factory() as session:
        restored = await SQLModelTripRepository(session).get_by_id(old.id, user)
        assert restored.destination.city == "Tokyo"
        assert restored.date_range == old.date_range
        assert restored.status == TripStatus.GENERATED
        assert [day.id for day in restored.days] == [day.id for day in old.days]
        assert (await session.execute(select(MessageModel).where(MessageModel.conversation_id == conversation))).scalars().all() == []
    assert (await operations.snapshot())["active"] == 0


@pytest.mark.asyncio
async def test_cancel_does_not_confirm_when_request_permit_cleanup_is_unconfirmed(operations):
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {})
    permit = await operations.acquire_permit("model", operation_id)
    await operations.cancel(operation_id, user)
    await operations.fail(operation_id, {"error": "planning_failed"})
    assert (await operations.get(operation_id, user)).state == "cancel_requested"
    assert (await operations.snapshot())["active"] == 1
    assert await operations.release_permit(permit)
    await operations.fail(operation_id, {"error": "planning_failed"})
    assert (await operations.get(operation_id, user)).state == "cancelled"


@pytest.mark.asyncio
async def test_success_committed_before_stop_is_immutable(operations):
    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {})
    await operations.complete_response(operation_id, {"answer": "completed"}, 200)
    terminal = await operations.cancel(operation_id, user)
    assert terminal.state == "succeeded"
    assert terminal.response == {"answer": "completed"}
    assert not await operations.cancellation_requested(operation_id)


@pytest.mark.asyncio
@pytest.mark.parametrize("claimed", [False, True])
@pytest.mark.parametrize("invalidated", ["trip", "conversation", "new_run"])
async def test_cancel_snapshot_never_resurrects_deleted_or_replaced_trip(operations, claimed, invalidated):
    from datetime import date
    from uuid import uuid7
    from src.domain.entities.trip import Trip, TripStatus
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.date_range import DateRange
    from src.infrastructure.persistence.models import TripModel
    from src.infrastructure.persistence.trip_repository import _trip_to_model

    user, conversation = await identity(operations)
    old = Trip(user, Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation, status=TripStatus.GENERATED)
    async with operations.factory() as session, session.begin():
        session.add(_trip_to_model(old))
    operation_id = uuid4()
    await operations.reserve(operation_id, user, "turn", conversation, {})
    replacement = Trip(user, Destination("Paris", "France"), old.date_range, id=old.id, conversation_id=conversation, run_id=uuid7())
    staged = await operations.complete_response(operation_id, {}, 200, trip=replacement)
    if claimed:
        assert await operations.claim_run(staged.run_id) == "claimed"
    deleted_at = datetime.now(UTC).replace(tzinfo=None)
    next_run = uuid7()
    async with operations.factory() as session, session.begin():
        if invalidated == "conversation":
            row = await session.get(ConversationModel, conversation)
            row.deleted_at = deleted_at
        else:
            row = await session.get(TripModel, old.id)
            if invalidated == "trip":
                row.deleted_at = deleted_at
            else:
                row.current_run_id = next_run
    await operations.cancel(operation_id, user)
    if claimed:
        assert not await operations.finish_run(staged.run_id, trip=replacement)
    assert (await operations.get(operation_id, user)).state == "cancelled"
    async with operations.factory() as session:
        row = await session.get(TripModel, old.id)
        assert row.city == "Paris"
        assert row.status == "PLANNING"
        if invalidated == "trip":
            assert row.deleted_at == deleted_at
        if invalidated == "new_run":
            assert row.current_run_id == next_run


@pytest.mark.asyncio
async def test_model_failure_preserves_recovery_code_in_conversation(operations):
    from datetime import date

    from src.domain.entities.trip import Trip
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination

    user, conversation = await identity(operations)
    operation_id = uuid4()
    await operations.reserve(operation_id, user, 'create', conversation, {})
    trip = Trip(user, Destination('Tokyo', 'Japan'),
                DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=conversation)
    staged = await operations.complete_response(operation_id, {}, 200, trip=trip)
    assert await operations.claim_run(staged.run_id) == 'claimed'
    await operations.finish_run(staged.run_id, error={
        'error': 'model_quota_exceeded',
        'message': '今日模型调用额度已用尽，请于 2026-10-17T00:00:00+00:00 后重试。',
    })
    async with operations.factory() as session:
        message = (await session.execute(select(MessageModel).where(
            MessageModel.conversation_id == conversation))).scalar_one()
    assert message.content == ('model_quota_exceeded: 今日模型调用额度已用尽，'
                               '请于 2026-10-17T00:00:00+00:00 后重试。')
