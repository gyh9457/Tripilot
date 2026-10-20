from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
from src.domain.entities.conversation import Conversation
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.interfaces.planning_operations import PlanningOperation
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.time_slot import TimeSlot


def service():
    user, conversation, operation_id = uuid4(), uuid4(), uuid4()
    trip = Trip(
        user,
        Destination("上海", "中国"),
        DateRange(date(2026, 11, 1), date(2026, 11, 2)),
        conversation_id=conversation,
        status=TripStatus.GENERATED,
        days=[
            Day(
                day_number=n,
                date=date(2026, 11, n),
                items=[
                    TripItem(name=f"公园{n}", time_slot=TimeSlot(time(14), time(16)), order=1),
                    TripItem(type="hotel", name="原酒店", order=2),
                ],
            )
            for n in (1, 2)
        ],
    )
    trip.current_version_id = uuid4()
    operations = AsyncMock()
    operations.reserve.return_value = PlanningOperation(
        operation_id,
        "reserved",
        deadline=datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=300),
    )
    operations.cancellation_requested.return_value = False
    operations.get.return_value = PlanningOperation(operation_id, "dispatch_pending")
    operations.complete_response.return_value = PlanningOperation(
        operation_id, "dispatch_pending", trip.id, uuid4()
    )
    reads = AsyncMock()
    reads.context.return_value = ((Conversation(user_id=user, id=conversation), [], trip.id), trip)
    reads.pending_revision.return_value = None
    extractor, queue = AsyncMock(), AsyncMock()
    from src.domain.value_objects.requirement import ParsedRequirement

    extractor.parse.return_value = ParsedRequirement(
        trip.destination, trip.date_range, trip.preferences, action="revise"
    )
    return PlanningOperationUseCases(operations, reads, extractor, queue), trip, operation_id


@pytest.mark.asyncio
async def test_explicit_partial_turn_stages_only_scope_and_keeps_published_trip():
    app, trip, operation_id = service()
    result = await app.submit(
        trip.conversation_id,
        trip.user_id,
        operation_id,
        "保留第一天和酒店，只把第二天下午改成室内活动",
    )
    assert result.trip.status is TripStatus.GENERATED
    assert result.trip.days == trip.days
    assert result.revision["mode"] == "partial"
    assert result.revision["state"] == "accepted"
    assert result.revision["baseline_version_id"] == str(trip.current_version_id)
    staged = app.operations.complete_response.call_args.kwargs["revision"]
    assert staged["scope"]["day_number"] == 2
    assert staged["scope"]["period"] == "afternoon"
    assert str(trip.days[0].items[0].id) not in staged["scope"]["target_item_ids"]
    assert str(trip.days[1].items[1].id) not in staged["scope"]["target_item_ids"]
    app.extractor.parse.assert_not_awaited()
    assert app.queue.enqueue_trip_generation.await_count == 1


@pytest.mark.asyncio
async def test_ambiguous_partial_turn_clarifies_without_generation():
    app, trip, operation_id = service()
    result = await app.submit(trip.conversation_id, trip.user_id, operation_id, "下午换成室内活动")
    assert result.revision["state"] == "clarification"
    assert result.trip.status is TripStatus.GENERATED
    assert "哪" in result.assistant_message.content or "明确" in result.assistant_message.content
    assert app.operations.complete_response.call_args.kwargs.get("trip") is None
    app.queue.enqueue_trip_generation.assert_not_awaited()


@pytest.mark.asyncio
async def test_replayed_partial_turn_does_not_dispatch_again():
    from src.application.operation_codec import encode

    app, trip, operation_id = service()
    original = await app.submit(trip.conversation_id, trip.user_id, operation_id, "只改第二天下午")
    app.operations.reserve.return_value = PlanningOperation(
        operation_id, "running", response=encode(original)
    )
    replay = await app.submit(trip.conversation_id, trip.user_id, operation_id, "只改第二天下午")
    assert replay.revision == original.revision
    assert app.queue.enqueue_trip_generation.await_count == 1


@pytest.mark.asyncio
async def test_failed_partial_retry_reuses_scope_without_full_parser():
    from src.domain.services.itinerary_revision import resolve_revision

    app, trip, operation_id = service()
    scope = resolve_revision(trip, "只改第二天下午").scope
    app.reads.failed_revision.return_value = {
        "mode": "partial",
        "state": "accepted",
        "baseline_version_id": str(trip.current_version_id),
        "scope": scope.to_dict(),
    }
    result = await app.retry_generation(trip.conversation_id, trip.user_id, operation_id)
    assert result.status is TripStatus.GENERATED
    assert result.revision["scope"] == scope.to_dict()
    app.extractor.parse.assert_not_awaited()
    assert app.queue.enqueue_trip_generation.await_count == 1


@pytest.mark.asyncio
async def test_failed_partial_retry_rejects_newer_baseline():
    from src.domain.exceptions import PlanningAdmissionError
    from src.domain.services.itinerary_revision import resolve_revision

    app, trip, operation_id = service()
    app.reads.failed_revision.return_value = {
        "mode": "partial",
        "baseline_version_id": str(uuid4()),
        "scope": resolve_revision(trip, "只改第二天下午").scope.to_dict(),
    }
    with pytest.raises(PlanningAdmissionError) as error:
        await app.retry_generation(trip.conversation_id, trip.user_id, operation_id)
    assert error.value.code == "stale_itinerary_version"
    app.queue.enqueue_trip_generation.assert_not_awaited()


@pytest.mark.asyncio
async def test_real_negative_edit_and_information_followup_remain_a_scoped_clarification():
    app, trip, operation_id = service()
    trip.days[0].items[0].name = "鼓浪屿"
    result = await app.submit(trip.conversation_id, trip.user_id, operation_id, "不想去鼓浪屿")
    assert result.revision["state"] == "clarification"
    assert "第1天" in result.assistant_message.content
    app.extractor.parse.assert_not_awaited()
    app.queue.enqueue_trip_generation.assert_not_awaited()
    app.reads.pending_revision.return_value = result.revision
    followup = await app.submit(trip.conversation_id, trip.user_id, uuid4(), "需要补充什么信息")
    assert followup.revision["instruction"] == "不想去鼓浪屿"
    assert "第1天" in followup.assistant_message.content
    assert "全天" in followup.assistant_message.content
    app.extractor.parse.assert_not_awaited()
    accepted = await app.submit(trip.conversation_id, trip.user_id, uuid4(), "第一天全天")
    assert accepted.revision["state"] == "accepted"
    assert accepted.revision["scope"]["excluded_item_names"] == ["鼓浪屿"]
    assert "鼓浪屿" in accepted.assistant_message.content
    assert app.queue.enqueue_trip_generation.await_count == 1


@pytest.mark.asyncio
async def test_real_explicit_exclusion_turn_freezes_constraint_without_full_generation():
    app, trip, operation_id = service()
    trip.days[0].items[0].name = "鼓浪屿"
    result = await app.submit(
        trip.conversation_id,
        trip.user_id,
        operation_id,
        "修改第一天全天，移除鼓浪屿并换成其他活动，保留酒店。",
    )
    assert result.revision["state"] == "accepted"
    assert result.revision["scope"]["excluded_item_names"] == ["鼓浪屿"]
    assert result.trip.status is TripStatus.GENERATED
    assert trip.days[0].items[0].name == "鼓浪屿"
    app.extractor.parse.assert_not_awaited()
