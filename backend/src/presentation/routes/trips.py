import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import suppress
from uuid import UUID, uuid4

import redis.asyncio as aioredis
from anyio import CancelScope
from fastapi import APIRouter, Depends, Response, Header, Query
from fastapi.responses import StreamingResponse
from opentelemetry import trace
from opentelemetry.trace import Link, SpanKind

from src.application.use_cases.requirement_use_cases import ParseRequirementUseCase
from src.application.use_cases.trip_use_cases import TripUseCases
from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.entities.user import User
from src.domain.exceptions import InvalidCredentialsError, InvalidTokenError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.preferences import TravelPreferences
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.observability.tracing import TRIP_ID, extract_trace_context
from src.presentation.dependencies import (
    get_current_user,
    get_planning_activity_use_cases,
    get_paid_user,
    get_redis,
    get_requirement_use_cases,
    get_stream_session_check,
    get_trip_use_cases,
)
from src.presentation.schemas.trips import (
    CreateTripRequest,
    DayIn,
    ParsedRequirementOut,
    ParseRequirementRequest,
    TripOut,
    UpdateTripRequest,
)

from src.presentation.schemas.planning_activity import PlanningActivitiesPage

router = APIRouter(prefix="/trips", tags=["trips"])
tracer = trace.get_tracer(__name__)


def _set_trip_id(trip_id: UUID) -> None:
    trace.get_current_span().set_attribute(TRIP_ID, str(trip_id))


def _day_from_out(d: DayIn, trip: Trip) -> Day:
    existing_day = next((day for day in trip.days if str(day.id) == d.id), None)
    existing_items = {str(item.id): item.id for item in existing_day.items} if existing_day else {}
    saved_items = {str(item.id): item for item in existing_day.items} if existing_day else {}
    # Only unchanged saved content may retain server-attached official evidence.
    # Public payload fields cannot forge or replace the provenance.
    unchanged = set()
    for it in d.items:
        old = saved_items.get(it.id)
        slot = TimeSlot(it.start_time, it.end_time) if it.start_time and it.end_time else None
        if (old is not None and existing_day.day_number == d.day_number
                and existing_day.date == d.date and old.type == it.type
                and old.name == it.name and old.description == it.description
                and old.location == it.location and old.time_slot == slot):
            unchanged.add(it.id)
    items = [
        TripItem(
            id=existing_items.get(it.id, uuid4()),
            type=it.type,
            name=it.name,
            description=it.description,
            location=it.location,
            knowledge_evidence=saved_items[it.id].knowledge_evidence if it.id in unchanged else [],
            knowledge_unknowns=saved_items[it.id].knowledge_unknowns if it.id in unchanged else [],
            time_slot=TimeSlot(start=it.start_time, end=it.end_time)
            if it.start_time and it.end_time
            else None,
            order=it.order,
        )
        for it in d.items
    ]
    return Day(id=existing_day.id if existing_day else uuid4(),
               day_number=d.day_number, date=d.date, items=items, cover_image=d.cover_image)


@router.post("", response_model=TripOut, status_code=201)
async def create_trip(
    body: CreateTripRequest,
    response: Response,
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    current_user: User = Depends(get_paid_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    # conversation-native-ui D1：创建 upsert —— 同会话已存在行程返回 200，新建返回 201。
    with tracer.start_as_current_span(
        "trip.create", record_exception=False
    ) as create_span:
        trip, created = await trips.create_trip(
            current_user.id,
            Destination(
                city=body.destination.city,
                country=body.destination.country,
                region=body.destination.region,
            ),
            DateRange(
                start_date=body.date_range.start_date,
                end_date=body.date_range.end_date,
            ),
            TravelPreferences(**body.preferences.model_dump()),
            conversation_id=body.conversation_id,
            operation_id=idempotency_key,
        )
        create_span.set_attribute(TRIP_ID, str(trip.id))
    response.status_code = 201 if created else 200
    _set_trip_id(trip.id)
    return TripOut.from_domain(trip)


@router.post("/parse", response_model=ParsedRequirementOut, status_code=200)
async def parse_requirement(
    body: ParseRequirementRequest,
    idempotency_key: UUID = Header(alias="Idempotency-Key"),
    current_user: User = Depends(get_paid_user),
    parse_use_cases: ParseRequirementUseCase = Depends(get_requirement_use_cases),
) -> ParsedRequirementOut:
    parsed = await parse_use_cases.parse(body.text, user_id=current_user.id, operation_id=idempotency_key)
    return ParsedRequirementOut.from_domain(parsed)


@router.get("", response_model=list[TripOut])
async def list_trips(
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> list[TripOut]:
    return [TripOut.from_domain(t) for t in await trips.list_trips(current_user.id)]


@router.get("/{trip_id}", response_model=TripOut)
async def get_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    _set_trip_id(trip_id)
    trip = await trips.get_trip(trip_id, current_user.id)
    return TripOut.from_domain(trip)


@router.patch("/{trip_id}", response_model=TripOut)
async def update_trip(
    trip_id: UUID,
    body: UpdateTripRequest,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> TripOut:
    _set_trip_id(trip_id)
    trip = await trips.get_trip(trip_id, current_user.id)
    if body.status is not None and body.status != TripStatus.GENERATED.value:
        from src.domain.exceptions import RequirementLimitError
        raise RequirementLimitError("已发布方案的状态不能通过直接编辑回退。")
    if body.status is not None:
        trip.status = TripStatus(body.status)
    if body.days is not None:
        trip.days = [_day_from_out(d, trip) for d in body.days]
    updated = await trips.update_trip(trip, baseline_version_id=body.baseline_version_id)
    return TripOut.from_domain(updated)


@router.get("/{trip_id}/versions/{version_id}")
async def get_trip_version(
    trip_id: UUID,
    version_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
):
    return await trips.get_version(trip_id, current_user.id, version_id)


@router.get("/{trip_id}/versions/{version_id}/diff")
async def get_trip_version_diff(
    trip_id: UUID,
    version_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
):
    return await trips.get_version_diff(trip_id, current_user.id, version_id)


@router.delete("/{trip_id}", status_code=204)
async def delete_trip(
    trip_id: UUID,
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
) -> None:
    _set_trip_id(trip_id)
    await trips.delete_trip(trip_id, current_user.id)


def _sse_event(data: dict) -> str:
    return f"event: status\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _progress_sse_event(data: dict) -> str:
    return f"event: progress\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _generation_terminal_sse(trip_id: UUID, run_id: str, stage: str, status: TripStatus) -> str:
    completed = stage == "completed"
    return _sse_event({
        "trip_id": str(trip_id),
        "status": TripStatus.GENERATED.value if completed else status.value,
        "failed": not completed,
        "run_id": run_id,
        "operation_state": "succeeded" if completed else "failed",
    })


async def _status_stream(
    trip_id: UUID,
    user_id: UUID,
    trips: TripUseCases,
    redis: aioredis.Redis,
) -> AsyncGenerator[str, None]:
    from src.infrastructure.runtime_resources import subscription_pubsub
    from src.infrastructure.persistence.planning_activity import activity_channel
    from src.presentation.schemas.planning_activity import PlanningActivityOut
    from pydantic import ValidationError
    pubsub = subscription_pubsub(redis)
    channel = RedisStatusPublisher.channel(trip_id)
    progress = RedisGenerationProgress(redis)
    draft_channel = progress.draft_channel(trip_id)
    try:
        trip = await trips.get_trip(trip_id, user_id)
        planning = getattr(trips, "planning", None)
        operation = None
        if planning is not None and trip.operation_id is not None:
            operation = await planning.operations.get(trip.operation_id, user_id)
            if operation.state in {"failed", "timed_out", "interrupted", "succeeded", "cancelled", "cancel_requested"}:
                yield _sse_event({"trip_id": str(trip_id), "status": trip.status.value,
                    "failed": operation.state in {"failed", "timed_out", "interrupted"}, "run_id": str(operation.run_id), "operation_state": operation.state,
                    "result_version_id": str(operation.result_version_id) if operation.result_version_id else None,
                    "no_change": operation.no_change})
                return
        await pubsub.subscribe(channel, progress.channel(trip_id), activity_channel(trip_id), draft_channel)
        # generation-hardening D4：补 created_at，前端据此算「已等待 Xs」，
        # 刷新/重连后时间戳一致（避免本地计时归零跳变）。
        yield _sse_event(
            {
                "trip_id": str(trip_id),
                "status": trip.status.value,
                "created_at": trip.created_at.isoformat() if trip.created_at else None,
                **({"run_id": str(operation.run_id), "operation_state": operation.state} if operation else {}),
            }
        )
        partial_active = operation is not None and operation.revision and operation.revision.get('mode') == 'partial'
        if trip.status != TripStatus.PLANNING and not partial_active:
            return
        expected_run = (operation.run_id if operation else None) or getattr(trip, "run_id", None)
        latest = await progress.snapshot(trip_id)
        if latest is not None and (expected_run is not None and latest.run_id != expected_run or await progress.current_run(trip_id) != latest.run_id):
            latest = None
        last_run = str(latest.run_id) if latest else None
        last_seq = latest.seq if latest else -1
        if latest is not None:
            yield _progress_sse_event(latest.to_dict())
            if latest.stage.value in {"completed", "failed"}:
                yield _generation_terminal_sse(trip_id, str(latest.run_id), latest.stage.value, trip.status)
                return
        draft_run = expected_run or await progress.current_run(trip_id)
        draft_seq = -1
        if draft_run is not None and await progress.is_current(trip_id, draft_run):
            draft = await progress.draft_snapshot(trip_id, draft_run)
            if draft is not None:
                draft_seq = draft["seq"]
                yield f"event: draft\ndata: {json.dumps(draft, ensure_ascii=False)}\n\n"
        async for message in pubsub.listen():
            if message["type"] != "message":
                continue
            payload = json.loads(message["data"])
            if message["channel"] == draft_channel:
                current_run = await progress.current_run(trip_id)
                if (
                    current_run is None
                    or (expected_run is not None and current_run != expected_run)
                    or payload.get("trip_id") != str(trip_id)
                    or payload.get("run_id") != str(current_run)
                    or type(payload.get("seq")) is not int
                ):
                    continue
                if draft_run == current_run and payload["seq"] <= draft_seq:
                    continue
                draft_run, draft_seq = current_run, payload["seq"]
                yield f"event: draft\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                continue
            if message['channel'] == activity_channel(trip_id):
                current_run = expected_run or await progress.current_run(trip_id)
                if payload.get('trip_id') != str(trip_id) or current_run is None or payload.get('run_id') != str(current_run):
                    continue
                try:
                    PlanningActivityOut.model_validate(payload)
                except ValidationError:
                    continue
                yield f"event: activity\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
                continue
            if message["channel"] == progress.channel(trip_id):
                if payload.get("trip_id") != str(trip_id):
                    continue
                current_run = expected_run or await progress.current_run(trip_id)
                if current_run is None or payload.get("run_id") != str(current_run):
                    continue
                if payload["run_id"] == last_run and payload["seq"] <= last_seq:
                    continue
                last_run, last_seq = payload["run_id"], payload["seq"]
                yield _progress_sse_event(payload)
                if payload["stage"] in {"completed", "failed"}:
                    yield _generation_terminal_sse(trip_id, payload["run_id"], payload["stage"], trip.status)
                    return
                continue
            if payload.get("run_id"):
                current_run = expected_run or await progress.current_run(trip_id)
                if current_run is not None and payload["run_id"] != str(current_run):
                    continue
            remote_context = extract_trace_context(payload.get("trace"))
            remote_span_context = trace.get_current_span(
                remote_context
            ).get_span_context()
            links = [Link(remote_span_context)] if remote_span_context.is_valid else []
            with tracer.start_as_current_span(
                "deliver trip.status",
                kind=SpanKind.CONSUMER,
                links=links,
                attributes={
                    "messaging.system": "redis",
                    "messaging.operation.type": "process",
                    TRIP_ID: str(trip_id),
                },
            ):
                event = _sse_event(
                    {key: value for key, value in payload.items() if key != "trace"}
                )
            yield event
            # 失败事件状态仍是 PLANNING（行程不回翻终态），需单独判 failed 收尾，
            # 否则流不关闭，未主动断开的订阅端会一直挂着等不到 GENERATED。
            if payload.get("operation_state") in {"cancel_requested", "cancelled"}:
                return
            if payload.get("failed"):
                return
            if TripStatus(payload["status"]) != TripStatus.PLANNING:
                return
    finally:
        await pubsub.aclose()


async def _authenticated_stream(
    events: AsyncGenerator[str, None],
    check: Callable[[], Awaitable[object]],
    interval: float = 15,
) -> AsyncGenerator[str, None]:
    pending = None
    try:
        with CancelScope(shield=True):
            await check()
        while True:
            pending = asyncio.ensure_future(anext(events))
            while True:
                done, _ = await asyncio.wait({pending}, timeout=interval)
                # Complete an in-flight DB revalidation even on disconnect;
                # repeated AnyIO cancellation can otherwise poison the pool.
                with CancelScope(shield=True):
                    await check()
                if done:
                    break
            try:
                event = pending.result()
            except StopAsyncIteration:
                return
            yield event
    except (InvalidCredentialsError, InvalidTokenError):
        return
    finally:
        with CancelScope(shield=True):
            if pending is not None:
                pending.cancel()
                with suppress(asyncio.CancelledError, StopAsyncIteration):
                    await pending
            await events.aclose()


@router.get("/{trip_id}/stream")
async def stream_trip_status(
    trip_id: UUID,
    check: Callable[[], Awaitable[User]] = Depends(get_stream_session_check),
    current_user: User = Depends(get_current_user),
    trips: TripUseCases = Depends(get_trip_use_cases),
    redis: aioredis.Redis = Depends(get_redis),
) -> StreamingResponse:
    _set_trip_id(trip_id)
    await trips.get_trip(trip_id, current_user.id)  # 404 if not owner
    return StreamingResponse(
        _authenticated_stream(
            _status_stream(trip_id, current_user.id, trips, redis),
            check,
        ),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/{trip_id}/runs/{run_id}/activities", response_model=PlanningActivitiesPage, response_model_exclude_none=True)
async def get_planning_activities(
    trip_id: UUID, run_id: UUID,
    after_seq: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    activities = Depends(get_planning_activity_use_cases),
):
    return await activities.activities(trip_id,run_id,current_user.id,after_seq=after_seq,limit=limit)
