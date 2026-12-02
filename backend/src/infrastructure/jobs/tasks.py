from uuid import UUID

from arq.worker import Worker
from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode

from src.application.model_actor import model_actor
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.jobs.progress import RedisGenerationProgress
from src.infrastructure.jobs.publisher import RedisStatusPublisher
from src.infrastructure.llm.planner import LiteLLMItineraryPlanner
from src.infrastructure.llm.revision_planner import generate_revision
from src.infrastructure.observability.tracing import TRIP_ID, extract_trace_context

tracer = trace.get_tracer(__name__)


async def generate_itinerary(
    ctx: Worker,
    trip_id: str,
    user_id: str,
    trace_carrier: dict[str, str] | None = None,
    context: PlanningContext | None = None,
    run_id: str | None = None,
) -> None:
    parent = extract_trace_context(trace_carrier)
    with model_actor(UUID(user_id)), tracer.start_as_current_span(
        "process generate_itinerary",
        context=parent,
        kind=SpanKind.CONSUMER,
        record_exception=False,
        attributes={
            "messaging.system": "redis",
            "messaging.destination.name": "arq:queue",
            "messaging.operation.type": "process",
            TRIP_ID: trip_id,
        },
    ) as span:
        if run_id is None:
            span.set_attribute("tripilot.generation.skipped", True)
            return
        span.set_attribute("tripilot.run_id", run_id)
        try:
            await _durable_generate(ctx, UUID(trip_id), UUID(user_id), context, UUID(run_id))
        except Exception:
            span.set_attribute("error.type", "internal")
            span.set_status(Status(StatusCode.ERROR))
            raise


async def _durable_generate(ctx, trip_id, user_id, context, run_id):
    import asyncio
    from uuid import uuid5

    from arq import Retry

    from src.application.cleanup import finish_cleanup
    from src.application.operation_cancellation import managed_operation
    from src.application.operation_context import operation_context
    from src.application.planning_activity import ActivityRecorder, activity_context
    from src.application.use_cases.planning_operation_use_cases import failure
    from src.domain.entities.trip import TripStatus
    from src.domain.value_objects.generation_progress import GenerationStage
    from src.infrastructure.config import settings
    from src.infrastructure.llm.plan_preview import plan_preview
    from src.infrastructure.observability.generation import generation_telemetry
    from src.infrastructure.observability.metrics import planning_metrics
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
    from src.infrastructure.persistence.planning_operations import get_planning_operations, now_utc
    from src.infrastructure.persistence.planning_reads import SQLPlanningReads
    recorder = ActivityRecorder(SQLPlanningActivity(), run_id)
    operations = get_planning_operations()
    claim = await operations.claim_run(run_id)
    if claim == "defer":
        raise Retry(defer=2)
    if claim != "claimed":
        return
    from src.infrastructure.observability.generation import set_generation_attributes
    span = trace.get_current_span()
    op = None
    progress = None
    seq = 0
    draft_published = False
    trip = None
    revision_result = None
    error = None
    state = "failed"

    async def report(stage):
        nonlocal seq
        seq += 1
        if progress is not None:
            try:
                await progress.publish(trip_id, run_id, stage, seq)
            except Exception:  # noqa: BLE001, S110 - Progress publication is best effort after the DB claim.
                pass

    async def publish_draft(days):
        nonlocal seq, draft_published
        seq += 1
        try:
            async with asyncio.timeout(0.5):
                published = await progress.publish_draft(trip_id, run_id, seq, days)
            if published and days and not draft_published:
                span.add_event("planning.first_draft_published")
                draft_published = True
        except Exception:  # noqa: BLE001, S110 - Preview delivery is best effort.
            pass

    with generation_telemetry() as stats, planning_metrics() as metrics:
        metrics.start()
        try:
            op = await operations.run_operation(run_id)
            if op is None:
                raise RuntimeError("claimed operation missing")
            span.set_attribute("tripilot.operation_id", str(op.operation_id))
            progress = RedisGenerationProgress()
            with operation_context(op), activity_context(recorder):
                async with managed_operation(operations, op), asyncio.timeout(settings.planning_job_timeout_seconds):
                    trip = await SQLPlanningReads().trip(trip_id, user_id)
                    if trip is None:
                        raise RuntimeError("trip was deleted")
                    await recorder.emit(uuid5(run_id, 'queued'), 'phase', 'queued', 'succeeded')
                    await recorder.phase('preparing')
                    await report(GenerationStage.STARTED)
                    if op.revision and op.revision.get('mode') == 'partial':
                        from src.domain.exceptions import PlanningAdmissionError
                        from src.domain.services.itinerary_revision import trip_from_snapshot
                        baseline_id = op.revision.get('baseline_version_id')
                        if baseline_id:
                            if str(trip.current_version_id) != baseline_id:
                                raise PlanningAdmissionError('stale_itinerary_version', http_status=409)
                            version = await SQLPlanningReads().version(trip_id, user_id, UUID(baseline_id))
                            if version is None:
                                raise PlanningAdmissionError('stale_itinerary_version', http_status=409)
                            trip = trip_from_snapshot(version['snapshot'])
                        with plan_preview(publish_draft, op.revision["scope"]):
                            planned = await generate_revision(trip, op.revision, context, progress=report)
                        trip = planned.trip
                        revision_result = {'candidates': planned.candidates, 'indoor_evidence': planned.indoor_evidence}
                    else:
                        with plan_preview(publish_draft):
                            trip = await LiteLLMItineraryPlanner().generate(trip, context, progress=report)
                    trip.status = TripStatus.GENERATED
        except (Exception, asyncio.CancelledError) as exc:  # noqa: BLE001 - Every claimed run receives a durable safe terminal.
            error = failure(exc)
            expired = op is not None and op.deadline is not None and op.deadline <= now_utc()
            state = "timed_out" if isinstance(exc, TimeoutError) or isinstance(exc, asyncio.CancelledError) and expired else "interrupted" if isinstance(exc, asyncio.CancelledError) else "failed"
            if state == "timed_out":
                error = failure(TimeoutError())
            trip = None
        finally:
            async def persist_terminal():
                # Capture gets its own bounded allowance; it must never spend
                # the deadline reserved for the business terminal transaction.
                try:
                    async with asyncio.timeout(6):
                        if trip is not None:
                            await recorder.phase('saving')
                        await recorder.complete(failed=trip is None)
                except Exception:  # noqa: BLE001 - Recording cannot prevent terminal persistence.
                    recorder.lost = True
                async with asyncio.timeout(settings.database_pool_timeout_seconds + 3):
                    kwargs = {'trip': trip, 'error': error, 'state': state}
                    if revision_result is not None and trip is not None:
                        kwargs['revision_result'] = revision_result
                    try:
                        committed = await operations.finish_run(run_id, **kwargs)
                    except Exception as save_error:  # noqa: BLE001 - Rollback precedes a separate safe failure terminal.
                        committed = await operations.finish_run(run_id, error=failure(save_error), state='failed')
                    terminal = await operations.run_operation(run_id) if committed else None
                return committed, terminal

            committed, terminal = await finish_cleanup(persist_terminal(), settings.database_pool_timeout_seconds + 10)
            if terminal is not None and terminal.state != "succeeded":
                trip = None
                state = terminal.state if terminal.state in {"failed", "timed_out", "interrupted", "cancelled"} else "failed"
                error = terminal.error
            metrics.finish("success" if committed and trip else {"failed": "failure", "timed_out": "timeout", "interrupted": "interrupted", "cancelled": "interrupted"}[state], "none" if committed and trip else (error or {}).get("error", "operation_interrupted"))
            set_generation_attributes(span, stats)
            if committed:
                if terminal is not None and terminal.state == "succeeded":
                    attributes: dict[str, str | bool] = {"tripilot.result.no_change": terminal.no_change}
                    if terminal.result_version_id is not None:
                        attributes["tripilot.result_version_id"] = str(terminal.result_version_id)
                    span.add_event("planning.result_persisted", attributes)
                if state != "cancelled":
                    await report(GenerationStage.COMPLETED if trip else GenerationStage.FAILED)
                if progress is not None:
                    try:
                        async with asyncio.timeout(0.5):
                            await progress.clear_draft(trip_id, run_id)
                    except Exception:  # noqa: BLE001, S110 - The draft also expires automatically.
                        pass
                try:
                    final_trip = await SQLPlanningReads().trip(trip_id, user_id) if state == "cancelled" or op and op.revision and op.revision.get('mode') == 'partial' else trip
                    await RedisStatusPublisher().publish(trip_id, final_trip.status if final_trip else TripStatus.PLANNING, failed=trip is None and state != "cancelled", run_id=run_id, operation_state=terminal.state if terminal else None)
                except Exception:  # noqa: BLE001, S110 - Publication cannot reverse the committed terminal.
                    pass
