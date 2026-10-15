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
