"""Shared capacity transitions, serialized by one short PostgreSQL transaction."""
import logging
import os
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4, uuid5, uuid7
from copy import deepcopy
import asyncio

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from src.application.operation_identity import fingerprint
from src.domain.entities.conversation import Message, MessageRole, MessageType
from src.domain.exceptions import ConversationNotFoundError, PlanningAdmissionError
from src.domain.interfaces.planning_operations import (
    ACTIVE_STATES,
    TERMINAL_STATES,
    PlanningOperation,
)
from src.infrastructure.config import settings
from src.infrastructure.observability.tracing import current_trace_id
from src.infrastructure.persistence.conversation_repository import _message_to_model
from src.infrastructure.persistence.database import bounded_session, get_session_factory
from src.infrastructure.persistence.models import (
    ConversationModel,
    MessageModel,
    PlanningCapacityGuard,
    PlanningExternalPermit,
    PlanningOperationModel,
    PlanningRunModel,
    TripModel,
    ItineraryVersionModel,
)
from src.infrastructure.persistence.trip_repository import _trip_to_model

logger = logging.getLogger(__name__)

PROCESS_OWNER = os.getenv("PLANNING_OWNER_INSTANCE") or str(uuid4())


@dataclass(frozen=True)
class _PlanningTransition:
    state: str
    operation_id: UUID
    run_id: UUID | None
    queue_seconds: float | None = None
    execution_seconds: float | None = None
    cancel_seconds: float | None = None
    error_code: str | None = None


def now_utc():
    return datetime.now(UTC).replace(tzinfo=None)


def _operation(model):
    return PlanningOperation(model.operation_id, model.state, model.trip_id, model.run_id,
                             model.response, model.response_status, model.error, model.deadline,
                             deepcopy(model.revision), model.result_version_id, model.no_change)


def safe_error(code, *, operation_id=None, run_id=None):
    exc = PlanningAdmissionError(code, operation_id=operation_id, run_id=run_id)
    return {"error": code, "message": str(exc), "http_status": exc.http_status,
            **({"retry_after": exc.retry_after} if exc.retry_after else {})}


class SQLPlanningOperations:
    def __init__(self, factory=None, config=settings, owner=None):
        self.factory = factory or get_session_factory()
        self.config = config
        self.owner = owner or PROCESS_OWNER

    @asynccontextmanager
    async def transaction(self):
        try:
            async with bounded_session(self.factory, timeout_seconds=self.config.database_pool_timeout_seconds) as session, session.begin():
                # Locks and unavailable storage cannot leave a request hanging indefinitely.
                await session.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                await session.execute(text("SET LOCAL statement_timeout = '5000ms'"))
                await session.execute(insert(PlanningCapacityGuard).values(id=1).on_conflict_do_nothing())
                await session.execute(select(PlanningCapacityGuard).where(PlanningCapacityGuard.id == 1).with_for_update())
                yield session
            from src.infrastructure.observability.metrics import (
                record_planning_admission,
                record_planning_transition,
            )
            for transition in session.info.get("planning_transitions", []):
                record_planning_transition(
                    transition.state, queue_seconds=transition.queue_seconds,
                    execution_seconds=transition.execution_seconds,
                    cancel_seconds=transition.cancel_seconds,
                )
                details = ""
                if transition.state in TERMINAL_STATES:
                    details = f" error_code={transition.error_code or 'none'}"
                    trace_id = current_trace_id()
                    if trace_id is not None:
                        details += f" trace_id={trace_id}"
                logger.info("planning.transition operation_id=%s run_id=%s state=%s%s",
                            transition.operation_id, transition.run_id, transition.state, details)
            for event in session.info.get("activity_notifications", []):
                try:
                    from src.infrastructure.persistence.planning_activity import publish_activity
                    async with asyncio.timeout(2):
                        await publish_activity(event)
                except Exception:
                    pass
            if session.info.get("planning_admitted"):
                record_planning_admission("accepted")
        except PlanningAdmissionError as exc:
            from src.infrastructure.observability.metrics import record_planning_admission
            record_planning_admission("rejected", exc.code)
            raise
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise PlanningAdmissionError("admission_unavailable") from exc

    async def get(self, operation_id, user_id):
        try:
            async with bounded_session(self.factory, timeout_seconds=self.config.database_pool_timeout_seconds) as session:
                model = await session.get(PlanningOperationModel, operation_id)
                if model is None or model.user_id != user_id:
                    raise PlanningAdmissionError("operation_not_found")
                return _operation(model)
        except (SQLAlchemyError, OSError, TimeoutError) as exc:
            raise PlanningAdmissionError("admission_unavailable", operation_id=operation_id) from exc

    async def active_operation_id(self, conversation_id, user_id):
        async with bounded_session(self.factory) as session:
            return await session.scalar(select(PlanningOperationModel.operation_id).where(
                PlanningOperationModel.conversation_id == conversation_id,
                PlanningOperationModel.user_id == user_id,
                PlanningOperationModel.state.in_(ACTIVE_STATES)))

    async def cancellation_requested(self, operation_id):
        async with bounded_session(self.factory, timeout_seconds=self.config.database_pool_timeout_seconds) as session:
            op = await session.get(PlanningOperationModel, operation_id)
            return op is not None and op.cancel_requested_at is not None

    async def cancel(self, operation_id, user_id):
        async with self.transaction() as session:
            op = await session.get(PlanningOperationModel, operation_id)
            if op is None or op.user_id != user_id:
                raise PlanningAdmissionError("operation_not_found")
            if op.state in ACTIVE_STATES and op.state != "cancel_requested":
                op.cancel_requested_at = now_utc()
                run = await session.get(PlanningRunModel, op.run_id, with_for_update=True) if op.run_id else None
                if op.state in ("dispatch_pending", "queued") and op.owner_instance is None:
                    await self._finish(session, op, run, "cancelled", safe_error("operation_cancelled"))
                else:
                    session.info.setdefault("planning_transitions", []).append(
                        _PlanningTransition("cancel_requested", op.operation_id, op.run_id)
                    )
                    op.state = "cancel_requested"
                    if run:
                        run.state = "cancel_requested"
            return _operation(op)

    async def reserve(self, operation_id, user_id, kind, conversation_id, payload, *, message=None):
        digest = fingerprint(payload)
        async with self.transaction() as session:
            existing = await session.get(PlanningOperationModel, operation_id)
            if existing is not None:
                if existing.user_id != user_id:
                    raise PlanningAdmissionError("operation_not_found")
                if (existing.kind, existing.conversation_id, existing.fingerprint) != (kind, conversation_id, digest):
                    raise PlanningAdmissionError("idempotency_conflict", operation_id=operation_id)
                if existing.state == "cancel_requested":
                    raise PlanningAdmissionError("operation_in_progress", operation_id=operation_id, run_id=existing.run_id)
                if existing.error or existing.response is not None:
                    return _operation(existing)
                raise PlanningAdmissionError("operation_in_progress", operation_id=operation_id, run_id=existing.run_id)
            if conversation_id is not None:
                conv = await session.get(ConversationModel, conversation_id)
                if conv is None or conv.user_id != user_id or conv.deleted_at is not None:
                    raise ConversationNotFoundError("conversation not found or not owned")
                active = (await session.execute(select(PlanningOperationModel).where(
                    PlanningOperationModel.conversation_id == conversation_id,
                    PlanningOperationModel.state.in_(ACTIVE_STATES)))).scalars().first()
                if active is not None:
                    raise PlanningAdmissionError("generation_in_progress", operation_id=active.operation_id, run_id=active.run_id)
            user_count = await session.scalar(select(func.count()).select_from(PlanningOperationModel).where(
                PlanningOperationModel.user_id == user_id, PlanningOperationModel.state.in_(ACTIVE_STATES)))
            if user_count >= self.config.planning_user_limit:
                raise PlanningAdmissionError("user_concurrency_exceeded")
            count = await session.scalar(select(func.count()).select_from(PlanningOperationModel).where(PlanningOperationModel.state.in_(ACTIVE_STATES)))
            if count >= self.config.planning_active_limit:
                raise PlanningAdmissionError("system_capacity_exceeded")
            # Legacy message IDs cannot be rerun when the original result was never cached.
            if message is not None and await session.get(MessageModel, message.id) is not None:
                raise PlanningAdmissionError("idempotency_conflict", "历史操作无法重放，请使用新操作标识。", operation_id=operation_id)
            model = PlanningOperationModel(operation_id=operation_id, user_id=user_id, kind=kind,
                conversation_id=conversation_id, fingerprint=digest, owner_instance=self.owner,
                deadline=now_utc() + timedelta(seconds=self.config.planning_parse_timeout_seconds))
            session.add(model)
            session.info["planning_admitted"] = True
            if message is not None:
                session.add(_message_to_model(message))
                conv.updated_at = now_utc()
            await session.flush()
            return _operation(model)

    async def _owned_reserved(self, session, operation_id):
        op = await session.get(PlanningOperationModel, operation_id)
        if op is not None and op.cancel_requested_at is not None:
            raise PlanningAdmissionError("operation_cancelled", operation_id=operation_id)
        if op is None or op.owner_instance != self.owner or op.state != "reserved" or op.deadline <= now_utc():
            raise PlanningAdmissionError("operation_timeout", operation_id=operation_id)
        if op.conversation_id:
            conv = await session.get(ConversationModel, op.conversation_id)
            if conv is None or conv.deleted_at is not None or conv.user_id != op.user_id:
                raise ConversationNotFoundError("conversation not found")
        return op

    async def complete_response(self, operation_id, response, status, *, trip=None, assistant=None, revision=None):
        async with self.transaction() as session:
            op = await self._owned_reserved(session, operation_id)
            op.response, op.response_status = response, status
            op.revision = deepcopy(revision)
            if assistant is not None:
                session.add(_message_to_model(assistant))
            if trip is None:
                op.state, op.finished_at, op.owner_instance = "succeeded", now_utc(), None
            else:
                run_id = trip.run_id if hasattr(trip, "run_id") and trip.run_id else uuid7()
                previous = await session.get(TripModel, trip.id, with_for_update=True)
                if previous is not None and run_id == previous.current_run_id:
                    run_id = uuid7()
                if (trip.user_id != op.user_id or trip.conversation_id != op.conversation_id
                        or previous is not None and (previous.user_id != op.user_id or previous.deleted_at is not None or previous.conversation_id != op.conversation_id)):
                    raise PlanningAdmissionError('operation_not_found')
                if revision and revision.get('mode') == 'partial':
                    baseline_id = UUID(revision['baseline_version_id'])
                    baseline = await session.get(ItineraryVersionModel, baseline_id)
                    if (previous is None or previous.status != 'GENERATED' or previous.current_version_id != baseline_id
                            or baseline is None or baseline.trip_id != previous.id):
                        raise PlanningAdmissionError('stale_itinerary_version', http_status=409)
                    # The planner's mutable Trip cannot alter accepted content.
                    previous.current_run_id = run_id
                else:
                    if previous is not None and trip.current_version_id != previous.current_version_id:
                        raise PlanningAdmissionError('stale_itinerary_version', http_status=409)
                    op.revision = {'mode': 'full', 'state': 'accepted', 'baseline_version_id': str(previous.current_version_id) if previous and previous.current_version_id else None}
                    if previous is not None and previous.status == "GENERATED":
                        from src.application.operation_codec import encode
                        op.previous_trip = encode(previous.model_dump(mode="json"))
                    model = _trip_to_model(trip)
                    model.current_run_id = run_id
                    await session.merge(model)
                await session.flush()
                op.trip_id, op.run_id = trip.id, run_id
                await session.execute(delete(MessageModel).where(MessageModel.conversation_id == op.conversation_id,
                    MessageModel.type == MessageType.GENERATION_FAILED.value))
                deadline = now_utc() + timedelta(seconds=self.config.planning_queue_timeout_seconds)
                session.add(PlanningRunModel(run_id=run_id, operation_id=op.operation_id, trip_id=trip.id, deadline=deadline, activity_version=1, activity_history_state="partial"))
                op.state, op.owner_instance, op.deadline = "dispatch_pending", None, deadline
            await session.flush()
            return _operation(op)

    async def mark_queued(self, run_id):
        async with self.transaction() as session:
            run = await session.get(PlanningRunModel, run_id, with_for_update=True)
            if run and run.state == "dispatch_pending":
                op = await session.get(PlanningOperationModel, run.operation_id)
                run.state, run.queued_at, op.state = "queued", now_utc(), "queued"

    async def queue_failed(self, run_id):
        async with self.transaction() as session:
            run = await session.get(PlanningRunModel, run_id, with_for_update=True)
            if run is None:
                raise PlanningAdmissionError("admission_unavailable")
            op = await session.get(PlanningOperationModel, run.operation_id)
            if run.state in ("dispatch_pending", "queued"):
                op.response, op.response_status = None, None
                await self._finish(session, op, run, "failed", safe_error("queue_unavailable"))
            return _operation(op)

    async def fail(self, operation_id, error, *, state="failed"):
        async with self.transaction() as session:
            op = await session.get(PlanningOperationModel, operation_id)
            if op is None:
                raise PlanningAdmissionError("operation_not_found")
            if op.state in ACTIVE_STATES and op.owner_instance == self.owner:
                await self._finish(session, op, None, state, error)
            return _operation(op)

    async def _finish(self, session, op, run, state, error):
        if op.cancel_requested_at is not None:
            permit = await session.scalar(select(PlanningExternalPermit.token).where(PlanningExternalPermit.operation_id == op.operation_id).limit(1))
            if permit is not None:
                return
            state, error = "cancelled", safe_error("operation_cancelled")
            op.response, op.response_status = None, None
            if op.previous_trip and (op.revision or {}).get("mode") != "partial":
                current_trip = await session.get(TripModel, op.trip_id, with_for_update=True)
                conversation = await session.get(ConversationModel, op.conversation_id, with_for_update=True) if op.conversation_id else None
                if (current_trip is not None and current_trip.deleted_at is None
                        and current_trip.current_run_id == op.run_id
                        and conversation is not None and conversation.deleted_at is None):
                    restored = TripModel.model_validate(op.previous_trip)
                    restored.current_run_id = op.run_id
                    await session.merge(restored)
        op.state, op.error, op.finished_at, op.owner_instance = state, error, now_utc(), None
        if run:
            if run.activity_version is not None:
                from src.infrastructure.persistence.models import PlanningActivityEventModel
                from src.infrastructure.persistence.planning_activity import append_in_session
                from types import SimpleNamespace
                closed = True
                # Keep activity-only mutations off the live ORM run. A failed
                # savepoint must not expire business attributes or need a read.
                activity_run = SimpleNamespace(run_id=run.run_id, trip_id=run.trip_id, activity_seq=run.activity_seq)
                event = None
                try:
                    async with asyncio.timeout(2), session.begin_nested():
                        latest = (await session.execute(select(PlanningActivityEventModel).where(
                            PlanningActivityEventModel.run_id == run.run_id).order_by(
                            PlanningActivityEventModel.seq.desc()).limit(1))).scalars().first()
                        if latest and latest.payload.get('code') == 'saving' and latest.state == 'running':
                            event = append_in_session(session, activity_run, op, latest.activity_id, 'phase', 'saving',
                                                      'succeeded' if state == 'succeeded' else 'failed')
                            await session.flush()
                except Exception:  # noqa: BLE001 - Savepoint failure cannot reverse the business terminal.
                    closed = False
                if closed and event is not None:
                    run.activity_seq = activity_run.activity_seq
                    session.info.setdefault('activity_notifications', []).append(event)
                run.activity_history_state = 'available' if closed and run.activity_complete else 'partial'
            run.state, run.error, run.finished_at, run.owner_instance = state, error, op.finished_at, None
        queue_seconds = (run.started_at - run.created_at).total_seconds() if run and run.started_at else None
        execution_seconds = (run.finished_at - run.started_at).total_seconds() if run and run.started_at else None
        cancel_seconds = (op.finished_at - op.cancel_requested_at).total_seconds() if op.cancel_requested_at else None
        session.info.setdefault("planning_transitions", []).append(_PlanningTransition(
            state, op.operation_id, op.run_id, queue_seconds=queue_seconds,
            execution_seconds=execution_seconds, cancel_seconds=cancel_seconds,
            error_code=error.get("error") if error else None,
        ))
        if error and state != "cancelled" and op.trip_id and op.conversation_id:
            content = error.get("message", "行程生成失败，请重试。")
            if (op.revision or {}).get("mode") == "partial":
                content = f"本次修改未保存，原方案仍可查看。{content}"
            if error.get("error", "").startswith("model_"):
                content = f"{error['error']}: {content}"
            message = Message(id=uuid5(op.operation_id, "generation-failed"), conversation_id=op.conversation_id,
                role=MessageRole.ASSISTANT, type=MessageType.GENERATION_FAILED, content=content)
            await session.execute(insert(MessageModel).values(**_message_to_model(message).model_dump()).on_conflict_do_nothing())

    async def claim_run(self, run_id):
        async with self.transaction() as session:
            run = await session.get(PlanningRunModel, run_id, with_for_update=True)
            if run is None or run.state not in ("dispatch_pending", "queued"):
                return "skip"
            op = await session.get(PlanningOperationModel, run.operation_id)
            trip = await session.get(TripModel, run.trip_id)
            conv = await session.get(ConversationModel, op.conversation_id)
            if trip is None or trip.current_run_id != run_id or trip.deleted_at or conv is None or conv.deleted_at or trip.user_id != op.user_id or conv.user_id != op.user_id:
                await self._finish(session, op, run, "interrupted", safe_error("operation_interrupted"))
                return "skip"
            if run.deadline <= now_utc():
                await self._finish(session, op, run, "timed_out", safe_error("operation_timeout"))
                return "skip"
            count = await session.scalar(select(func.count()).select_from(PlanningRunModel).where(
                PlanningRunModel.state.in_(("running", "suspect", "cancel_requested"))))
            if count >= self.config.planning_execution_limit:
                return "defer"
            run.state, op.state = "running", "running"
            run.owner_instance, op.owner_instance = self.owner, self.owner
            run.started_at, op.started_at = now_utc(), now_utc()
            run.deadline = op.deadline = now_utc() + timedelta(seconds=self.config.planning_job_timeout_seconds)
            return "claimed"

    async def run_operation(self, run_id):
        async with bounded_session(self.factory, timeout_seconds=self.config.database_pool_timeout_seconds) as session:
            run = await session.get(PlanningRunModel, run_id, with_for_update=True)
            op = await session.get(PlanningOperationModel, run.operation_id) if run else None
            return _operation(op) if op else None

    async def finish_run(self, run_id, *, trip=None, revision_result=None, error=None, state="failed"):
        from src.domain.services.itinerary_revision import merge_revision, trip_from_snapshot, RevisionValidationError
        from src.domain.value_objects.itinerary_revision import RevisionScope
        from src.infrastructure.persistence.itinerary_versions import append_version
        async with self.transaction() as session:
            run = await session.get(PlanningRunModel, run_id, with_for_update=True)
            if run is None or run.state not in ("running", "suspect", "cancel_requested") or run.owner_instance != self.owner:
                return False
            op = await session.get(PlanningOperationModel, run.operation_id)
            current_trip = await session.get(TripModel, run.trip_id, with_for_update=True)
            conversation = await session.get(ConversationModel, op.conversation_id, with_for_update=True) if op.conversation_id else None
            current = (current_trip is not None and current_trip.current_run_id == run_id
                and current_trip.deleted_at is None and current_trip.user_id == op.user_id
                and current_trip.conversation_id == op.conversation_id
                and conversation is not None and conversation.deleted_at is None and conversation.user_id == op.user_id)
            publishing = trip is not None or revision_result is not None
            valid = (publishing and current and op.state == "running" and op.owner_instance == self.owner
                     and op.cancel_requested_at is None and op.deadline > now_utc() and run.deadline > now_utc())
            revision = op.revision or {}
            if valid:
                base = UUID(revision['baseline_version_id']) if revision.get('baseline_version_id') else None
                if current_trip.current_version_id != base:
                    await self._finish(session, op, run, 'failed', safe_error('stale_itinerary_version'))
                    return True
                scope = None
                if revision.get('mode') == 'partial':
                    baseline = await session.get(ItineraryVersionModel, base) if base else None
                    if baseline is None or baseline.trip_id != current_trip.id:
                        await self._finish(session, op, run, 'failed', safe_error('stale_itinerary_version'))
                        return True
                    try:
                        if revision_result is None:
                            raise RevisionValidationError('缺少局部修改候选。')
                        resolved_scope = RevisionScope.from_dict(revision['scope'])
                        merged = merge_revision(trip_from_snapshot(baseline.snapshot), resolved_scope,
                            revision_result['candidates'], indoor_evidence=revision_result.get('indoor_evidence', {}))
                    except (RevisionValidationError, KeyError, ValueError, TypeError) as exc:
                        await self._finish(session, op, run, 'failed', {'error': 'invalid_revision', 'message': str(exc)})
                        return True
                    if merged.no_change:
                        op.no_change, op.result_version_id = True, base
                        await self._finish(session, op, run, 'succeeded', None)
                        return True
                    trip = merged.trip
                    scope = {**revision['scope'], 'replacements': merged.replacements}
                elif trip is None or trip.id != current_trip.id or trip.user_id != op.user_id or trip.conversation_id != op.conversation_id:
                    await self._finish(session, op, run, 'failed', safe_error('operation_interrupted'))
                    return True
                trip.current_version_id = current_trip.current_version_id
                trip.run_id = run_id
                model = await session.merge(_trip_to_model(trip))
                version = await append_version(session, trip, model, kind='partial' if revision.get('mode') == 'partial' else 'generation',
                    scope=scope, operation_id=op.operation_id, run_id=run_id)
                op.result_version_id = version.id
                await self._finish(session, op, run, 'succeeded', None)
            else:
                if publishing and (op.deadline <= now_utc() or run.deadline <= now_utc()):
                    state, error = "timed_out", safe_error("operation_timeout")
                await self._finish(session, op, run, state, error or safe_error("operation_interrupted"))
            return bool(current) and op.state != "cancel_requested"

    async def acquire_permit(self, kind, operation_id=None):
        if kind not in {"model", "mcp"}:
            raise ValueError("unknown external capacity kind")
        async with self.transaction() as session:
            if operation_id:
                op = await session.get(PlanningOperationModel, operation_id)
                if op is not None and op.cancel_requested_at is not None:
                    raise PlanningAdmissionError("operation_cancelled", operation_id=operation_id)
                if op is None or op.owner_instance != self.owner or op.state not in ("reserved", "running") or op.deadline <= now_utc():
                    raise PlanningAdmissionError("operation_timeout", operation_id=operation_id)
                deadline = op.deadline
            else:
                # Direct model callers retain protection even outside a planning operation.
                deadline = now_utc() + timedelta(seconds=self.config.model_timeout_seconds)
            suspect = await session.scalar(select(func.count()).select_from(PlanningOperationModel).where(
                PlanningOperationModel.owner_instance == self.owner, PlanningOperationModel.state == "suspect"))
            if suspect:
                raise PlanningAdmissionError("operation_interrupted", operation_id=operation_id)
            count = await session.scalar(select(func.count()).select_from(PlanningExternalPermit).where(PlanningExternalPermit.kind == kind))
            limit = self.config.planning_model_limit if kind == "model" else self.config.planning_mcp_limit
            if count >= limit:
                return None
            token = uuid4()
            session.add(PlanningExternalPermit(token=token, kind=kind, operation_id=operation_id,
                owner_instance=self.owner, deadline=deadline))
            return token

    async def release_permit(self, token):
        async with self.transaction() as session:
            permit = await session.get(PlanningExternalPermit, token)
            if permit is None or permit.owner_instance != self.owner:
                return False
            await session.delete(permit)
            return True

    async def expire(self, *, now=None):
        now = now or now_utc()
        async with self.transaction() as session:
            ops = (await session.execute(select(PlanningOperationModel).where(
                PlanningOperationModel.state.in_(ACTIVE_STATES), PlanningOperationModel.deadline <= now))).scalars().all()
            for op in ops:
                run = await session.get(PlanningRunModel, op.run_id, with_for_update=True) if op.run_id else None
                if op.state in ("dispatch_pending", "queued") and op.owner_instance is None:
                    await self._finish(session, op, run, "timed_out", safe_error("operation_timeout"))
                elif op.state != "cancel_requested" and op.deadline + timedelta(seconds=self.config.planning_cleanup_grace_seconds) <= now:
                    op.state = "suspect"
                    if run:
                        run.state = "suspect"
            return len(ops)

    async def reconcile(self, owner=None, *, confirmed_stopped=False, all_owners=False):
        if not confirmed_stopped or (not owner and not all_owners) or (owner and all_owners):
            raise ValueError("reconcile requires explicit confirmation that this exact owner stopped")
        async with self.transaction() as session:
            query = select(PlanningOperationModel).where(PlanningOperationModel.state.in_(ACTIVE_STATES))
            if not all_owners:
                query = query.where(PlanningOperationModel.owner_instance == owner)
            ops = (await session.execute(query)).scalars().all()
            for op in ops:
                await session.execute(delete(PlanningExternalPermit).where(PlanningExternalPermit.operation_id == op.operation_id))
                run = await session.get(PlanningRunModel, op.run_id, with_for_update=True) if op.run_id else None
                await self._finish(session, op, run, "interrupted", safe_error("operation_interrupted"))
            legacy_count = 0
            if all_owners:
                # Historical untracked jobs cannot run in the guarded worker. Once all
                # owners are confirmed stopped, give their PLANNING trips a safe terminal.
                legacy = (await session.execute(select(TripModel).join(ConversationModel,
                    TripModel.conversation_id == ConversationModel.id).where(
                    TripModel.status == "PLANNING", TripModel.current_run_id.is_(None),
                    TripModel.deleted_at.is_(None), ConversationModel.deleted_at.is_(None)))).scalars().all()
                for trip in legacy:
                    operation_id = uuid5(trip.id, "legacy-generation-interrupted")
                    run_id = uuid5(trip.id, "legacy-generation-run")
                    op = PlanningOperationModel(operation_id=operation_id, user_id=trip.user_id,
                        conversation_id=trip.conversation_id, kind="legacy", fingerprint=fingerprint({"trip_id": str(trip.id)}),
                        state="interrupted", trip_id=trip.id, run_id=run_id, deadline=now_utc())
                    session.add(op)
                    await session.flush()
                    run = PlanningRunModel(run_id=run_id, operation_id=operation_id, trip_id=trip.id,
                        state="interrupted", deadline=now_utc())
                    session.add(run)
                    trip.current_run_id = run_id
                    await self._finish(session, op, run, "interrupted", safe_error("operation_interrupted"))
                    legacy_count += 1
            permits = delete(PlanningExternalPermit)
            if not all_owners:
                permits = permits.where(PlanningExternalPermit.owner_instance == owner)
            await session.execute(permits)
            return len(ops) + legacy_count

    async def snapshot(self):
        async with bounded_session(self.factory, timeout_seconds=self.config.database_pool_timeout_seconds) as session:
            rows = (await session.execute(select(PlanningOperationModel.state, func.count()).group_by(PlanningOperationModel.state))).all()
            states = dict(rows)
            permits = dict((await session.execute(select(PlanningExternalPermit.kind, func.count()).group_by(PlanningExternalPermit.kind))).all())
            return {"active": sum(states.get(state, 0) for state in ACTIVE_STATES),
                "reserved": states.get("reserved", 0), "queued": states.get("queued", 0) + states.get("dispatch_pending", 0),
                "running": states.get("running", 0), "suspect": states.get("suspect", 0),
                "cancel_requested": states.get("cancel_requested", 0), "cancelled": states.get("cancelled", 0),
                "model": permits.get("model", 0), "mcp": permits.get("mcp", 0)}


def get_planning_operations():
    return SQLPlanningOperations()
