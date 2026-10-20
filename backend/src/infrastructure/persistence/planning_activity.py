"""Short run-locked transactions and owner-scoped durable activity reads."""

import asyncio
import base64
import json
from datetime import UTC, datetime
from uuid import UUID, uuid5

from sqlalchemy import select, tuple_
from sqlalchemy.exc import SQLAlchemyError

from src.domain.exceptions import PlanningAdmissionError
from src.domain.interfaces.planning_operations import TERMINAL_STATES
from src.domain.value_objects.planning_activity import PlanningActivityEvent, activity_summary
from src.infrastructure.persistence.database import bounded_session, get_session_factory
from src.infrastructure.persistence.models import (
    ConversationModel,
    ItineraryVersionModel,
    MessageModel,
    PlanningActivityEventModel,
    PlanningOperationModel,
    PlanningRunModel,
    TripModel,
)


def activity_channel(trip_id):
    return f"trip:{trip_id}:activity"


async def publish_activity(event):
    from src.infrastructure.runtime_resources import get_business_redis

    await get_business_redis().publish(
        activity_channel(event["trip_id"]), json.dumps(event, ensure_ascii=False)
    )


def availability(run):
    return "legacy" if run.activity_version is None else run.activity_history_state


def append_in_session(
    session, run, op, activity_id, kind, code, state, *, subject=None, count=None
):
    run.activity_seq += 1
    event = PlanningActivityEvent(
        conversation_id=op.conversation_id,
        trip_id=run.trip_id,
        operation_id=op.operation_id,
        run_id=run.run_id,
        activity_id=activity_id,
        seq=run.activity_seq,
        kind=kind,
        code=code,
        state=state,
        occurred_at=datetime.now(UTC).isoformat(),
        subject=subject,
        summary=activity_summary(code, state, count=count),
    ).to_dict()
    session.add(
        PlanningActivityEventModel(
            run_id=run.run_id,
            seq=run.activity_seq,
            activity_id=activity_id,
            state=state,
            payload=event,
        )
    )
    return event


class SQLPlanningActivity:
    def __init__(self, factory=None, *, notify=publish_activity):
        self.factory = factory or get_session_factory()
        self.notify = notify

    async def append(self, run_id, activity_id, kind, code, state, *, subject=None, count=None):
        async with asyncio.timeout(2):
            async with bounded_session(self.factory, timeout_seconds=2) as session, session.begin():
                run = await session.get(PlanningRunModel, run_id, with_for_update=True)
                if run is None or run.state in TERMINAL_STATES or run.activity_version is None:
                    return None
                existing = await session.scalar(
                    select(PlanningActivityEventModel).where(
                        PlanningActivityEventModel.run_id == run_id,
                        PlanningActivityEventModel.activity_id == activity_id,
                        PlanningActivityEventModel.state == state,
                    )
                )
                if existing is not None:
                    return existing.payload
                op = await session.get(PlanningOperationModel, run.operation_id)
                event = append_in_session(
                    session, run, op, activity_id, kind, code, state, subject=subject, count=count
                )
            # A notification is expendable; its row has committed before publication.
        try:
            async with asyncio.timeout(2):
                await self.notify(event)
        except Exception:  # noqa: BLE001, S110 - Committed history survives notification failure.
            pass
        return event

    async def complete(self, run_id, *, lost=False):
        async with asyncio.timeout(2):
            async with bounded_session(self.factory, timeout_seconds=2) as session, session.begin():
                run = await session.get(PlanningRunModel, run_id, with_for_update=True)
                if run and run.state not in TERMINAL_STATES:
                    queued = await session.scalar(
                        select(PlanningActivityEventModel.seq).where(
                            PlanningActivityEventModel.run_id == run_id,
                            PlanningActivityEventModel.activity_id == uuid5(run_id, "queued"),
                            PlanningActivityEventModel.state == "running",
                        )
                    )
                    run.activity_complete = not lost and queued is not None

    async def _owned(self, session, trip_id, run_id, user_id):
        row = (
            await session.execute(
                select(PlanningRunModel, PlanningOperationModel)
                .join(
                    PlanningOperationModel,
                    PlanningOperationModel.operation_id == PlanningRunModel.operation_id,
                )
                .join(TripModel, TripModel.id == PlanningRunModel.trip_id)
                .join(
                    ConversationModel,
                    ConversationModel.id == PlanningOperationModel.conversation_id,
                )
                .where(
                    PlanningRunModel.run_id == run_id,
                    PlanningRunModel.trip_id == trip_id,
                    PlanningOperationModel.trip_id == trip_id,
                    PlanningOperationModel.run_id == run_id,
                    TripModel.conversation_id == ConversationModel.id,
                    TripModel.user_id == user_id,
                    PlanningOperationModel.user_id == user_id,
                    ConversationModel.user_id == user_id,
                    TripModel.deleted_at.is_(None),
                    ConversationModel.deleted_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise PlanningAdmissionError("operation_not_found")
        return row

    async def activities(self, trip_id, run_id, user_id, *, after_seq=0, limit=100):
        try:
            async with bounded_session(self.factory) as session:
                run, op = await self._owned(session, trip_id, run_id, user_id)
                rows = (
                    (
                        await session.execute(
                            select(PlanningActivityEventModel)
                            .where(
                                PlanningActivityEventModel.run_id == run_id,
                                PlanningActivityEventModel.seq > after_seq,
                            )
                            .order_by(PlanningActivityEventModel.seq)
                            .limit(limit + 1)
                        )
                    )
                    .scalars()
                    .all()
                )
                items = [row.payload for row in rows[:limit]]
                return {
                    "items": items,
                    "next_seq": items[-1]["seq"] if items else after_seq,
                    "has_more": len(rows) > limit,
                    "run_state": op.state,
                    "history_availability": availability(run),
                }
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise PlanningAdmissionError("activity_unavailable") from exc

    async def runs(self, conversation_id, user_id, *, before=None, limit=20):
        cursor = None
        if before:
            try:
                created, run_id = json.loads(base64.urlsafe_b64decode(before.encode()))
                cursor = (datetime.fromisoformat(created), UUID(run_id))
            except (ValueError, TypeError, UnicodeError) as exc:
                raise PlanningAdmissionError("invalid_cursor", http_status=422) from exc
        try:
            async with bounded_session(self.factory) as session:
                conv = await session.get(ConversationModel, conversation_id)
                if conv is None or conv.user_id != user_id or conv.deleted_at is not None:
                    raise PlanningAdmissionError("operation_not_found")
                query = (
                    select(PlanningRunModel, PlanningOperationModel, MessageModel.id, ItineraryVersionModel.id)
                    .join(
                        PlanningOperationModel,
                        PlanningOperationModel.operation_id == PlanningRunModel.operation_id,
                    )
                    .join(TripModel, TripModel.id == PlanningRunModel.trip_id)
                    .outerjoin(
                        MessageModel,
                        (MessageModel.id == PlanningOperationModel.operation_id)
                        & (MessageModel.conversation_id == conversation_id),
                    )
                    .outerjoin(
                        ItineraryVersionModel,
                        (ItineraryVersionModel.run_id == PlanningRunModel.run_id)
                        & (ItineraryVersionModel.trip_id == TripModel.id),
                    )
                    .where(
                        PlanningOperationModel.conversation_id == conversation_id,
                        PlanningOperationModel.user_id == user_id,
                        TripModel.user_id == user_id,
                        TripModel.conversation_id == conversation_id,
                        TripModel.deleted_at.is_(None),
                    )
                )
                if cursor:
                    query = query.where(
                        tuple_(PlanningRunModel.created_at, PlanningRunModel.run_id) < cursor
                    )
                rows = (
                    await session.execute(
                        query.order_by(
                            PlanningRunModel.created_at.desc(), PlanningRunModel.run_id.desc()
                        ).limit(limit + 1)
                    )
                ).all()
                items = []
                for run, op, message_id, version_id in rows[:limit]:
                    result_version_id = op.result_version_id
                    if result_version_id is None and op.state == "succeeded":
                        result_version_id = version_id
                    items.append(
                        {
                            "conversation_id": str(conversation_id),
                            "trip_id": str(run.trip_id),
                            "operation_id": str(op.operation_id),
                            "run_id": str(run.run_id),
                            "trigger_message_id": str(message_id) if message_id else None,
                            "created_at": run.created_at.replace(tzinfo=UTC).isoformat(),
                            "started_at": run.started_at.replace(tzinfo=UTC).isoformat()
                            if run.started_at
                            else None,
                            "finished_at": run.finished_at.replace(tzinfo=UTC).isoformat()
                            if run.finished_at
                            else None,
                            "state": op.state,
                            "history_availability": availability(run),
                            "revision": op.revision,
                            "result_version_id": str(result_version_id) if result_version_id else None,
                            "no_change": op.no_change,
                        }
                    )
                next_cursor = (
                    base64.urlsafe_b64encode(
                        json.dumps(
                            [
                                rows[limit - 1][0].created_at.isoformat(),
                                str(rows[limit - 1][0].run_id),
                            ]
                        ).encode()
                    ).decode()
                    if len(rows) > limit
                    else None
                )
                return {"items": items, "next_cursor": next_cursor}
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise PlanningAdmissionError("activity_unavailable") from exc
