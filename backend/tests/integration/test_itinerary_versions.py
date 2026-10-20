"""Real PostgreSQL immutable version publication and restricted revision boundaries."""

from copy import deepcopy
from datetime import date, time
from uuid import uuid4

import pytest
from sqlalchemy import func, select, text

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.exceptions import PlanningAdmissionError
from src.domain.services.itinerary_revision import resolve_revision, snapshot_trip
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.persistence.models import (
    ConversationModel,
    PlanningOperationModel,
    TripModel,
)
from src.infrastructure.persistence.planning_reads import SQLPlanningReads
from src.infrastructure.persistence.trip_repository import SQLModelTripRepository
from tests.integration.test_planning_operations import identity
from tests.integration.test_planning_operations import operations as planning_operations_fixture

operations = planning_operations_fixture


async def published(operations):
    user, conversation = await identity(operations)
    trip = Trip(
        user,
        Destination("Tokyo", "Japan"),
        DateRange(date(2026, 10, 1), date(2026, 10, 2)),
        conversation_id=conversation,
    )
    trip.days = [
        Day(
            day_number=n,
            cover_image=f"cover-{n}",
            items=[
                TripItem(name=f"Morning {n}", time_slot=TimeSlot(time(9), time(10)), order=0),
                TripItem(name=f"Afternoon {n}", time_slot=TimeSlot(time(13), time(14)), order=1),
                TripItem(type="hotel", name=f"Hotel {n}", order=2),
            ],
        )
        for n in (1, 2)
    ]
    op_id = uuid4()
    await operations.reserve(op_id, user, "create", conversation, {})
    op = await operations.complete_response(op_id, {}, 201, trip=trip)
    assert await operations.claim_run(op.run_id) == "claimed"
    trip.status = TripStatus.GENERATED
    await operations.finish_run(op.run_id, trip=trip)
    return await SQLPlanningReads(operations.factory).trip(trip.id, user)


async def revision(operations, trip):
    scope = resolve_revision(trip, "只修改第二天下午的活动").scope
    assert scope
    metadata = {
        "mode": "partial",
        "state": "accepted",
        "baseline_version_id": str(trip.current_version_id),
        "scope": scope.to_dict(),
        "instruction": scope.instruction,
    }
    op_id = uuid4()
    await operations.reserve(
        op_id, trip.user_id, "turn", trip.conversation_id, {"text": scope.instruction}
    )
    op = await operations.complete_response(
        op_id, {"revision": metadata}, 200, trip=deepcopy(trip), revision=metadata
    )
    return op, metadata


def candidate(trip, name="New gallery"):
    return {
        "replaces_item_id": str(trip.days[1].items[1].id),
        "type": "activity",
        "name": name,
        "description": "New exhibit",
        "location": None,
        "start_time": "13:00",
        "end_time": "14:00",
    }


@pytest.mark.asyncio
async def test_partial_admission_keeps_published_content_then_atomically_versions(operations):
    trip = await published(operations)
    assert trip.current_version_id is not None
    reads = SQLPlanningReads(operations.factory)
    before = await reads.version(trip.id, trip.user_id, trip.current_version_id)
    op, metadata = await revision(operations, trip)
    current = await reads.trip(trip.id, trip.user_id)
    assert snapshot_trip(current) == snapshot_trip(trip)
    assert current.status == TripStatus.GENERATED
    assert current.current_version_id == trip.current_version_id
    assert current.published_run_id == trip.run_id
    assert current.revision == metadata
    assert op.revision == metadata
    assert await operations.claim_run(op.run_id) == "claimed"
    assert await operations.finish_run(
        op.run_id, revision_result={"candidates": [candidate(trip)], "indoor_evidence": {}}
    )
    current = await reads.trip(trip.id, trip.user_id)
    assert current.current_version_id != trip.current_version_id
    assert current.published_run_id == op.run_id
    assert current.days[0] == trip.days[0]
    assert current.days[1].cover_image is None
    assert current.days[1].items[0].id == trip.days[1].items[0].id
    assert current.days[1].items[-1].id == trip.days[1].items[-1].id
    after = await reads.version(trip.id, trip.user_id, current.current_version_id)
    assert after["parent_version_id"] == str(trip.current_version_id)
    assert after["sequence"] == 2
    assert (await reads.version(trip.id, trip.user_id, trip.current_version_id)) == before
    diff = await reads.version_diff(trip.id, trip.user_id, current.current_version_id)
    assert [c["kind"] for c in diff["changes"]] == ["replaced"]
    assert diff["changes"][0]["after"]["name"] == "New gallery"
    assert not await operations.finish_run(
        op.run_id, revision_result={"candidates": [candidate(trip, "late")], "indoor_evidence": {}}
    )
    result = await operations.get(op.operation_id, trip.user_id)
    assert result.result_version_id == current.current_version_id


@pytest.mark.asyncio
async def test_no_change_does_not_create_version_or_move_result_ownership(operations):
    trip = await published(operations)
    op, _ = await revision(operations, trip)
    await operations.claim_run(op.run_id)
    old = trip.days[1].items[1]
    item = candidate(trip, old.name)
    item["description"] = old.description
    await operations.finish_run(
        op.run_id, revision_result={"candidates": [item], "indoor_evidence": {}}
    )
    result = await operations.get(op.operation_id, trip.user_id)
    current = await SQLPlanningReads(operations.factory).trip(trip.id, trip.user_id)
    assert result.no_change and result.result_version_id == trip.current_version_id
    assert current.current_version_id == trip.current_version_id
    assert current.published_run_id == trip.published_run_id
    assert snapshot_trip(current) == snapshot_trip(trip)


@pytest.mark.asyncio
@pytest.mark.parametrize("fence", ["cancel", "stale", "deleted", "owner", "deadline"])
async def test_partial_publish_checks_all_fences(operations, fence):
    from datetime import timedelta

    from src.infrastructure.persistence.planning_operations import now_utc

    trip = await published(operations)
    op, _ = await revision(operations, trip)
    await operations.claim_run(op.run_id)
    if fence == "cancel":
        await operations.cancel(op.operation_id, trip.user_id)
    else:
        async with operations.factory() as session, session.begin():
            row = await session.get(TripModel, trip.id)
            operation = await session.get(PlanningOperationModel, op.operation_id)
            if fence == "stale":
                row.current_version_id = None
            elif fence == "deleted":
                conversation = await session.get(ConversationModel, trip.conversation_id)
                conversation.deleted_at = now_utc()
            elif fence == "owner":
                row.user_id = (await identity(operations))[0]
            else:
                operation.deadline = now_utc() - timedelta(seconds=1)
    await operations.finish_run(
        op.run_id, revision_result={"candidates": [candidate(trip)], "indoor_evidence": {}}
    )
    result = await operations.get(op.operation_id, trip.user_id)
    assert result.state != "succeeded"
    assert result.result_version_id is None
    async with operations.factory() as session:
        row = await session.get(TripModel, trip.id)
        assert row.status == "GENERATED"
        assert row.city == "Tokyo"
    if fence == "stale":
        assert result.error["error"] == "stale_itinerary_version"


@pytest.mark.asyncio
async def test_version_reads_are_owned_and_soft_delete_aware(operations):
    trip = await published(operations)
    reads = SQLPlanningReads(operations.factory)
    other, _ = await identity(operations)
    for user, version in [(other, trip.current_version_id), (trip.user_id, uuid4())]:
        with pytest.raises(PlanningAdmissionError) as caught:
            await reads.version(trip.id, user, version)
        assert caught.value.http_status == 404
    async with operations.factory() as session, session.begin():
        conversation = await session.get(ConversationModel, trip.conversation_id)
        from src.infrastructure.persistence.planning_operations import now_utc

        conversation.deleted_at = now_utc()
    assert await reads.trip(trip.id, trip.user_id) is None
    with pytest.raises(PlanningAdmissionError) as caught:
        await reads.version_diff(trip.id, trip.user_id, trip.current_version_id)
    assert caught.value.http_status == 404


@pytest.mark.asyncio
async def test_manual_publication_requires_current_base_and_no_active_operation(operations):
    trip = await published(operations)
    changed = deepcopy(trip)
    changed.days[0].items[0].description = "Manually edited"
    async with operations.factory() as session:
        saved = await SQLModelTripRepository(session).publish_manual(
            changed, trip.current_version_id
        )
    assert saved.current_version_id != trip.current_version_id
    async with operations.factory() as session:
        with pytest.raises(PlanningAdmissionError) as caught:
            await SQLModelTripRepository(session).publish_manual(changed, trip.current_version_id)
    assert caught.value.http_status == 409
    await revision(operations, saved)
    async with operations.factory() as session:
        with pytest.raises(PlanningAdmissionError) as caught:
            await SQLModelTripRepository(session).publish_manual(saved, saved.current_version_id)
    assert caught.value.code == "generation_in_progress"


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["trip", "version", "terminal"])
async def test_terminal_write_failure_rolls_back_trip_and_snapshot(operations, stage):
    trip = await published(operations)
    op, _ = await revision(operations, trip)
    await operations.claim_run(op.run_id)
    table = {"trip": "trips", "version": "itinerary_versions", "terminal": "planning_operations"}[
        stage
    ]
    trigger_event = "INSERT" if stage == "version" else "UPDATE"
    condition = "NEW.state = 'succeeded'" if stage == "terminal" else "true"
    async with operations.factory() as session, session.begin():
        await session.execute(
            text(
                f"CREATE FUNCTION reject_revision_terminal() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN IF {condition} THEN RAISE EXCEPTION 'publication failure'; END IF; RETURN NEW; END $$"
            )
        )
        await session.execute(
            text(
                f"CREATE TRIGGER fail_terminal BEFORE {trigger_event} ON {table} FOR EACH ROW EXECUTE FUNCTION reject_revision_terminal()"
            )
        )
    try:
        with pytest.raises(PlanningAdmissionError):
            await operations.finish_run(
                op.run_id, revision_result={"candidates": [candidate(trip)], "indoor_evidence": {}}
            )
        current = await SQLPlanningReads(operations.factory).trip(trip.id, trip.user_id)
        assert snapshot_trip(current) == snapshot_trip(trip)
        assert current.current_version_id == trip.current_version_id
        assert (await operations.get(op.operation_id, trip.user_id)).state == "running"
        from src.infrastructure.persistence.models import ItineraryVersionModel

        async with operations.factory() as session:
            assert (
                await session.scalar(select(func.count()).select_from(ItineraryVersionModel)) == 1
            )
    finally:
        async with operations.factory() as session, session.begin():
            await session.execute(text(f"DROP TRIGGER fail_terminal ON {table}"))
            await session.execute(text("DROP FUNCTION reject_revision_terminal()"))


@pytest.mark.asyncio
async def test_migration_backfills_only_complete_generated_with_original_ids_and_null_dates(
    operations,
):
    from importlib.util import module_from_spec, spec_from_file_location
    from pathlib import Path

    from alembic.migration import MigrationContext
    from alembic.operations import Operations

    from src.infrastructure.persistence.models import ItineraryVersionModel
    from src.infrastructure.persistence.trip_repository import _trip_to_model

    user, conversation = await identity(operations)
    trip = Trip(
        user,
        Destination("Tokyo", "Japan"),
        DateRange(date(2026, 10, 1), date(2026, 10, 1)),
        conversation_id=conversation,
        status=TripStatus.GENERATED,
    )
    trip.days = [
        Day(
            items=[
                TripItem(
                    name="Museum",
                    time_slot=TimeSlot(time(13), time(14)),
                    location={"lat": 35, "lng": 139},
                )
            ]
        )
    ]
    async with operations.factory() as session, session.begin():
        session.add(_trip_to_model(trip))
    path = Path(__file__).parents[2] / "migrations/versions/b4d5e6f7a8b9_itinerary_versions.py"
    assert path.exists()
    spec = spec_from_file_location("itinerary_version_migration", path)
    migration = module_from_spec(spec)
    spec.loader.exec_module(migration)

    def migrate(connection):
        with Operations.context(MigrationContext.configure(connection)):
            migration.downgrade()
            migration.upgrade()

    async with operations.factory.kw["bind"].begin() as connection:
        await connection.run_sync(migrate)
    async with operations.factory() as session:
        row = await session.get(TripModel, trip.id)
        version = await session.get(ItineraryVersionModel, row.current_version_id)
        assert version.change_kind == "baseline"
        assert version.run_id is None
        assert version.snapshot == snapshot_trip(trip)


@pytest.mark.asyncio
async def test_clarification_and_failed_revision_reads_require_live_owned_conversation(operations):
    trip = await published(operations)
    reads = SQLPlanningReads(operations.factory)
    clarification = {"mode": "partial", "state": "clarification", "instruction": "修改下午"}
    clarify_id = uuid4()
    await operations.reserve(clarify_id, trip.user_id, "turn", trip.conversation_id, {})
    await operations.complete_response(clarify_id, {"revision": clarification}, 200)
    assert await reads.pending_revision(trip.conversation_id, trip.user_id) == clarification
    op, metadata = await revision(operations, trip)
    assert await reads.pending_revision(trip.conversation_id, trip.user_id) == clarification
    await operations.claim_run(op.run_id)
    await operations.finish_run(
        op.run_id, error={"error": "invalid_revision", "message": "invalid"}
    )
    assert await reads.failed_revision(trip.conversation_id, trip.user_id, op.run_id) == metadata
    assert await reads.failed_revision(trip.conversation_id, trip.user_id) == metadata
    other, _ = await identity(operations)
    for method, arguments in [
        (reads.pending_revision, (trip.conversation_id, other)),
        (reads.failed_revision, (trip.conversation_id, other, op.run_id)),
    ]:
        with pytest.raises(PlanningAdmissionError) as caught:
            await method(*arguments)
        assert caught.value.http_status == 404
    async with operations.factory() as session, session.begin():
        conversation = await session.get(ConversationModel, trip.conversation_id)
        from src.infrastructure.persistence.planning_operations import now_utc

        conversation.deleted_at = now_utc()
    with pytest.raises(PlanningAdmissionError) as caught:
        await reads.failed_revision(trip.conversation_id, trip.user_id, op.run_id)
    assert caught.value.http_status == 404


@pytest.mark.asyncio
async def test_reserved_parse_already_blocks_manual_publish(operations):
    trip = await published(operations)
    await operations.reserve(
        uuid4(), trip.user_id, "turn", trip.conversation_id, {"text": "parsing"}
    )
    async with operations.factory() as session:
        with pytest.raises(PlanningAdmissionError) as caught:
            await SQLModelTripRepository(session).publish_manual(trip, trip.current_version_id)
    assert caught.value.code == "generation_in_progress"
