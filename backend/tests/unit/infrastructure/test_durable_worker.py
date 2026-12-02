from datetime import date, datetime, timedelta
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
from src.domain.entities.trip import Trip
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.date_range import DateRange
from src.domain.interfaces.planning_operations import PlanningOperation


@pytest.mark.asyncio
async def test_worker_does_not_record_success_when_fenced_commit_is_rejected(monkeypatch, metric_reader):
    from src.infrastructure.jobs import tasks
    from src.infrastructure.persistence import planning_operations, planning_reads
    from src.application.operation_context import current_operation
    trip = Trip(uuid4(), Destination("Tokyo", "Japan"), DateRange(date(2026, 10, 1), date(2026, 10, 2)), conversation_id=uuid4())
    run = uuid4()
    op = PlanningOperation(uuid4(), "running", trip.id, run, deadline=datetime.now() + timedelta(seconds=300))
    operations = AsyncMock()
    operations.cancellation_requested.return_value = False
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
    monkeypatch.setattr(SQLPlanningActivity, 'append', AsyncMock())
    monkeypatch.setattr(SQLPlanningActivity, 'complete', AsyncMock())
    operations.claim_run.return_value = "claimed"
    operations.run_operation.return_value = op
    operations.finish_run.return_value = False
    monkeypatch.setattr(planning_operations, "get_planning_operations", lambda: operations)
    monkeypatch.setattr(planning_reads.SQLPlanningReads, "trip", AsyncMock(return_value=trip))
    async def generate(value, context=None, progress=None):
        assert current_operation().operation_id == op.operation_id
        return value
    planner = AsyncMock()
    planner.generate.side_effect = generate
    monkeypatch.setattr(tasks, "LiteLLMItineraryPlanner", lambda: planner)
    monkeypatch.setattr(tasks, "RedisGenerationProgress", lambda: AsyncMock())
    monkeypatch.setattr(tasks, "RedisStatusPublisher", lambda: AsyncMock())
    await tasks._durable_generate({}, trip.id, trip.user_id, None, run)
    data = metric_reader.get_metrics_data()
    metrics = data.resource_metrics[0].scope_metrics[0].metrics
    completed = next(metric for metric in metrics if metric.name == "tripilot.planning.completed")
    assert completed.data.data_points[0].attributes["result"] == "failure"


@pytest.mark.asyncio
async def test_untracked_legacy_job_never_starts_external_work(monkeypatch):
    from src.infrastructure.jobs import tasks
    from src.application.use_cases.trip_use_cases import TripUseCases
    completed = AsyncMock()
    executed = AsyncMock()
    monkeypatch.setattr(TripUseCases, "complete_generation", completed)
    monkeypatch.setattr(tasks, "_durable_generate", executed)
    await tasks.generate_itinerary({}, str(uuid4()), str(uuid4()))
    completed.assert_not_awaited()
    executed.assert_not_awaited()


@pytest.mark.asyncio
async def test_slow_activity_cleanup_does_not_consume_business_terminal_budget(monkeypatch):
    import asyncio
    from src.infrastructure.jobs import tasks
    from src.infrastructure.persistence import planning_operations, planning_reads, planning_activity
    from src.application.planning_activity import ActivityRecorder
    from src.infrastructure.config import settings
    trip = Trip(uuid4(), Destination('Tokyo','Japan'), DateRange(date(2026,10,1),date(2026,10,2)),conversation_id=uuid4())
    run=uuid4()
    op=PlanningOperation(uuid4(),'succeeded',trip.id,run,deadline=datetime.now()+timedelta(seconds=300))
    operations=AsyncMock()
    operations.claim_run.return_value='claimed'
    operations.cancellation_requested.return_value=False
    operations.run_operation.return_value=op
    operations.finish_run.return_value=True
    monkeypatch.setattr(planning_operations,'get_planning_operations',lambda:operations)
    monkeypatch.setattr(planning_reads.SQLPlanningReads,'trip',AsyncMock(return_value=trip))
    monkeypatch.setattr(planning_activity.SQLPlanningActivity,'append',AsyncMock())
    monkeypatch.setattr(planning_activity.SQLPlanningActivity,'complete',AsyncMock())
    original=ActivityRecorder.phase
    async def slow_phase(self,code):
        if code=='saving':
            await asyncio.sleep(1.05)
        await original(self,code)
    monkeypatch.setattr(ActivityRecorder,'phase',slow_phase)
    monkeypatch.setattr(settings,'database_pool_timeout_seconds',.01)
    planner=AsyncMock();planner.generate.return_value=trip
    monkeypatch.setattr(tasks,'LiteLLMItineraryPlanner',lambda:planner)
    monkeypatch.setattr(tasks,'RedisGenerationProgress',lambda:AsyncMock())
    monkeypatch.setattr(tasks,'RedisStatusPublisher',lambda:AsyncMock())
    await tasks._durable_generate({},trip.id,trip.user_id,None,run)
    assert operations.finish_run.await_count==1


@pytest.mark.asyncio
async def test_worker_routes_partial_run_to_restricted_planner_and_preserves_candidate_metadata(monkeypatch):
    from types import SimpleNamespace
    from src.infrastructure.jobs import tasks
    from src.infrastructure.persistence import planning_operations, planning_reads
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity
    from src.domain.entities.trip import TripStatus
    trip = Trip(uuid4(), Destination('Tokyo', 'Japan'),
                DateRange(date(2026, 10, 1), date(2026, 10, 2)),
                status=TripStatus.GENERATED, conversation_id=uuid4())
    run_id = uuid4()
    op = PlanningOperation(uuid4(), 'running', trip.id, run_id,
                           deadline=datetime.now() + timedelta(seconds=300),
                           revision={'mode': 'partial', 'scope': {'instruction': '只改第二天'}})
    operations = AsyncMock()
    operations.claim_run.return_value = 'claimed'
    operations.run_operation.return_value = op
    operations.cancellation_requested.return_value = False
    operations.finish_run.return_value = True
    monkeypatch.setattr(planning_operations, 'get_planning_operations', lambda: operations)
    monkeypatch.setattr(planning_reads.SQLPlanningReads, 'trip', AsyncMock(return_value=trip))
    monkeypatch.setattr(SQLPlanningActivity, 'append', AsyncMock())
    monkeypatch.setattr(SQLPlanningActivity, 'complete', AsyncMock())
    monkeypatch.setattr(tasks, 'RedisGenerationProgress', lambda: AsyncMock())
    monkeypatch.setattr(tasks, 'RedisStatusPublisher', lambda: AsyncMock())
    full = AsyncMock(side_effect=AssertionError('full generation must not run'))
    monkeypatch.setattr(tasks.LiteLLMItineraryPlanner, 'generate', full)
    planned = SimpleNamespace(trip=trip, candidates=[{'name': 'Indoor'}], indoor_evidence={'Indoor': {'source': 'amap'}})
    partial = AsyncMock(return_value=planned)
    monkeypatch.setattr(tasks, 'generate_revision', partial, raising=False)
    await tasks._durable_generate({}, trip.id, trip.user_id, None, run_id)
    assert partial.await_count == 1
    assert operations.finish_run.call_args.kwargs['revision_result'] == {
        'candidates': planned.candidates, 'indoor_evidence': planned.indoor_evidence}
    full.assert_not_awaited()


async def test_worker_traces_first_successfully_published_draft_and_persisted_result(monkeypatch, trace_recorder):
    from opentelemetry import trace

    from src.infrastructure.jobs import tasks
    from src.infrastructure.llm.plan_preview import preview_config
    from src.infrastructure.persistence import planning_operations, planning_reads
    from src.infrastructure.persistence.planning_activity import SQLPlanningActivity

    tracer, exporter = trace_recorder
    monkeypatch.setattr(tasks, "tracer", tracer)
    trip = Trip(uuid4(), Destination("成都", "中国"),
                DateRange(date(2026, 12, 16), date(2026, 12, 17)), conversation_id=uuid4())
    run_id = uuid4()
    version_id = uuid4()
    operation = PlanningOperation(uuid4(), "succeeded", trip.id, run_id, result_version_id=version_id)
    operations = AsyncMock()
    operations.claim_run.return_value = "claimed"
    operations.run_operation.return_value = operation
    operations.cancellation_requested.return_value = False
    operations.finish_run.return_value = True
    monkeypatch.setattr(planning_operations, "get_planning_operations", lambda: operations)
    monkeypatch.setattr(planning_reads.SQLPlanningReads, "trip", AsyncMock(return_value=trip))
    monkeypatch.setattr(SQLPlanningActivity, "append", AsyncMock())
    monkeypatch.setattr(SQLPlanningActivity, "complete", AsyncMock())
    progress = AsyncMock()
    progress.publish_draft.side_effect = [True, False, True, True]
    monkeypatch.setattr(tasks, "RedisGenerationProgress", lambda: progress)
    monkeypatch.setattr(tasks, "RedisStatusPublisher", lambda: AsyncMock())

    async def generate(value, context=None, progress=None):
        publish, _ = preview_config.get()
        await publish([])
        span = trace.get_current_span()
        assert not any(event.name == "planning.first_draft_published" for event in span.events)
        for day, expected in ((1, 0), (2, 1), (3, 1)):
            await publish([{"day_number": day, "items": [{"name": "PRIVATE_DRAFT"}]}])
            assert sum(event.name == "planning.first_draft_published" for event in span.events) == expected
        return value

    planner = AsyncMock()
    planner.generate.side_effect = generate
    monkeypatch.setattr(tasks, "LiteLLMItineraryPlanner", lambda: planner)
    await tasks.generate_itinerary({}, str(trip.id), str(trip.user_id), run_id=str(run_id))

    [span] = exporter.get_finished_spans()
    events = [event for event in span.events if event.name.startswith("planning.")]
    assert [event.name for event in events] == [
        "planning.first_draft_published", "planning.result_persisted",
    ]
    assert dict(events[-1].attributes) == {
        "tripilot.result.no_change": False, "tripilot.result_version_id": str(version_id),
    }
    assert "PRIVATE_DRAFT" not in span.to_json()
