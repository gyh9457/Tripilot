import asyncio
from typing import Any, cast
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from litellm import ModelResponse
from opentelemetry.sdk.metrics.export import MetricExporter, MetricExportResult
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.sdk.trace.sampling import TraceIdRatioBased

from src.application.model_actor import model_actor
from src.infrastructure.llm import client


def points(reader, name):
    data = reader.get_metrics_data()
    return [
        point
        for resource in data.resource_metrics if data is not None
        for scope in resource.scope_metrics
        for metric in scope.metrics if metric.name == name
        for point in metric.data.data_points
    ] if data is not None else []


def response(model="gpt-4o-mini", usage=None):
    return ModelResponse(
        model=model,
        usage=usage if usage is not None else {
            "prompt_tokens": 120, "completion_tokens": 45, "total_tokens": 165,
        },
        choices=[{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
    )


@pytest.mark.parametrize("ratio", [0.0, 0.1])
async def test_returned_cost_survives_generation_failure_and_trace_sampling(
    monkeypatch, metric_reader, ratio,
):
    from src.infrastructure.observability.generation import generation_telemetry

    tracer_provider = TracerProvider(sampler=TraceIdRatioBased(ratio))
    exporter = InMemorySpanExporter()
    tracer_provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(client, "tracer", tracer_provider.get_tracer("test"))

    async def complete(**kwargs):
        return response()

    monkeypatch.setattr(client, "acompletion", complete)
    with pytest.raises(RuntimeError), generation_telemetry():
        await client.llm_complete("secret prompt", "secret user")
        await client.llm_chat([])
        raise RuntimeError("planning failed after model returned")

    assert points(metric_reader, "tripilot.llm.calls")[0].value == 2
    assert points(metric_reader, "tripilot.llm.estimated_cost")[0].value == pytest.approx(0.00009)
    tokens = {p.attributes["direction"]: p.value for p in points(metric_reader, "tripilot.llm.tokens")}
    assert tokens == {"input": 240, "output": 90}
    assert not points(metric_reader, "tripilot.llm.cost_unknown")
    assert "secret" not in repr(metric_reader.get_metrics_data())
    if ratio == 0:
        assert not exporter.get_finished_spans()
    tracer_provider.shutdown()


async def test_llm_failed_attempt_and_later_response_count_separately(monkeypatch, metric_reader):
    calls = 0

    async def complete(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("provider failed")
        return response()

    monkeypatch.setattr(client, "acompletion", complete)
    with pytest.raises(RuntimeError):
        await client.llm_chat([])
    await client.llm_chat([])
    assert {p.attributes["result"]: p.value for p in points(metric_reader, "tripilot.llm.calls")} == {
        "failure": 1, "success": 1,
    }
    assert points(metric_reader, "tripilot.llm.estimated_cost")[0].value == pytest.approx(0.000045)


@pytest.mark.parametrize("method", ["chat", "complete"])
async def test_cancelled_model_attempt_is_counted_and_reraised(monkeypatch, metric_reader, method):
    async def cancelled(**kwargs):
        raise asyncio.CancelledError()

    monkeypatch.setattr(client, "acompletion", cancelled)
    with pytest.raises(asyncio.CancelledError):
        if method == "chat":
            await client.llm_chat([])
        else:
            await client.llm_complete("system", "user")
    attempts = points(metric_reader, "tripilot.llm.calls")
    assert len(attempts) == 1
    assert attempts[0].value == 1
    assert attempts[0].attributes["result"] == "failure"
    assert attempts[0].attributes["error_type"] == "worker_cancelled"


async def test_returned_usage_is_recorded_even_when_response_has_no_choices(monkeypatch, metric_reader):
    returned = response()
    returned.choices = []

    async def complete(**kwargs):
        return returned

    monkeypatch.setattr(client, "acompletion", complete)
    with pytest.raises(IndexError):
        await client.llm_complete("system", "user")
    assert points(metric_reader, "tripilot.llm.calls")[0].value == 1
    assert points(metric_reader, "tripilot.llm.estimated_cost")[0].value == pytest.approx(0.000045)


async def test_partial_usage_preserves_known_side_without_estimating_missing_tokens(monkeypatch, metric_reader):
    from types import SimpleNamespace

    returned = SimpleNamespace(
        model="gpt-4o-mini", usage=SimpleNamespace(prompt_tokens=120),
        choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content="ok"))],
    )

    async def complete(**kwargs):
        return returned

    monkeypatch.setattr(client, "acompletion", complete)
    await client.llm_chat([])
    assert [(p.attributes["direction"], p.value) for p in points(metric_reader, "tripilot.llm.tokens")] == [("input", 120)]
    assert [(p.attributes["direction"], p.value) for p in points(metric_reader, "tripilot.llm.usage_missing")] == [("output", 1)]
    assert not points(metric_reader, "tripilot.llm.estimated_cost")


async def test_metadata_without_prices_is_unknown_even_if_calculator_returns_zero(monkeypatch, metric_reader):
    monkeypatch.setattr(client, "get_model_info", lambda **kwargs: {"mode": "chat"})
    monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0)

    async def complete(**kwargs):
        return response()

    monkeypatch.setattr(client, "acompletion", complete)
    await client.llm_chat([])
    assert points(metric_reader, "tripilot.llm.cost_unknown")[0].attributes["reason"] == "price_unknown"
    assert not points(metric_reader, "tripilot.llm.estimated_cost")


async def test_zero_estimate_for_paid_tokens_is_unknown(monkeypatch, metric_reader):
    monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0)

    async def complete(**kwargs):
        return response()

    monkeypatch.setattr(client, "acompletion", complete)
    await client.llm_chat([])
    assert not points(metric_reader, "tripilot.llm.estimated_cost")
    assert points(metric_reader, "tripilot.llm.cost_unknown")[0].attributes["reason"] == "calculation_failed"


def test_planning_terminal_metrics_are_recorded_before_notifications_finish(monkeypatch, metric_reader):
    from src.infrastructure.observability import metrics

    clock = iter([10.0, 15.0])
    monkeypatch.setattr(metrics, "perf_counter", lambda: next(clock))
    with metrics.planning_metrics() as planning:
        planning.start()
        planning.finish("success")
        assert points(metric_reader, "tripilot.planning.completed")[0].value == 1
        assert points(metric_reader, "tripilot.planning.duration")[0].sum == 5.0
    assert points(metric_reader, "tripilot.planning.completed")[0].value == 1


@pytest.mark.parametrize("case, reason", [
    ("unknown_price", "price_unknown"),
    ("missing_usage", "usage_missing"),
    ("cost_error", "calculation_failed"),
    ("nonfinite", "calculation_failed"),
])
async def test_missing_cost_is_visible_without_zero_amount(monkeypatch, metric_reader, case, reason):
    returned = response(model="unmapped-provider-model") if case == "unknown_price" else response()
    if case == "missing_usage":
        cast(Any, returned).usage = None
    if case == "cost_error":
        def fail(**kwargs):
            raise ValueError("unavailable cost")
        monkeypatch.setattr(client, "completion_cost", fail)
    elif case == "nonfinite":
        monkeypatch.setattr(client, "completion_cost", lambda **kwargs: float("nan"))
    elif case == "unknown_price":
        monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0)

    async def complete(**kwargs):
        return returned

    monkeypatch.setattr(client, "acompletion", complete)
    await client.llm_chat([])
    assert not points(metric_reader, "tripilot.llm.estimated_cost")
    unknown = points(metric_reader, "tripilot.llm.cost_unknown")
    assert len(unknown) == 1 and unknown[0].value == 1
    assert unknown[0].attributes["reason"] == reason
    if case == "missing_usage":
        assert {p.attributes["direction"]: p.value for p in points(metric_reader, "tripilot.llm.usage_missing")} == {
            "input": 1, "output": 1,
        }


async def test_explicit_free_model_is_known_and_arbitrary_model_label_is_bounded(monkeypatch, metric_reader):
    monkeypatch.setattr(client, "get_model_info", lambda model: {
        "input_cost_per_token": 0.0, "output_cost_per_token": 0.0,
    })
    monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0)

    async def complete(**kwargs):
        return response(model="free-model")

    monkeypatch.setattr(client, "acompletion", complete)
    await client.llm_chat([])
    cost = points(metric_reader, "tripilot.llm.estimated_cost")
    assert cost[0].value == 0 and cost[0].attributes["model"] == "openai/gpt-4o-mini"
    from src.infrastructure.observability.metrics import _model_label
    assert _model_label("arbitrary/request-id-model") == "other"
    assert not points(metric_reader, "tripilot.llm.cost_unknown")


async def test_api_metrics_strip_unbounded_labels_and_count_error_responses(monkeypatch, metric_reader):
    from src.infrastructure.observability import metrics
    from src.presentation import app as app_module

    monkeypatch.setattr(app_module, "configure_observability", lambda name: None)
    app = app_module.create_app()

    @app.get("/metrics-test/{item_id}")
    async def route(item_id: str):
        if item_id == "failure":
            raise RuntimeError("test failure")
        return {"ok": True}

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test",
    ) as http:
        assert (await http.get("/metrics-test/request-id-secret?user_id=secret")).status_code == 200
        assert (await http.get("/metrics-test/failure")).status_code == 500
        assert (await http.get("/unknown/request-id-secret")).status_code == 404
    duration = points(metric_reader, "http.server.duration")
    assert {p.attributes["http.status_code"]: p.count for p in duration} == {200: 1, 500: 1, 404: 1}
    assert all(set(p.attributes) <= {"http.method", "http.status_code"} for p in duration)
    assert "secret" not in repr(metric_reader.get_metrics_data())
    assert metrics.get_metrics_provider() is not None


@pytest.mark.parametrize("service", ["tripilot-api", "tripilot-worker"])
def test_metrics_initialize_once_independently_and_flush_on_shutdown(monkeypatch, service):
    from src.infrastructure.config import settings
    from src.infrastructure.observability import metrics

    exporters = []

    class Exporter(MetricExporter):
        def __init__(self, **kwargs):
            super().__init__()
            self.batches = []
            self.closed = False
            exporters.append(self)

        def export(self, metrics_data, timeout_millis=10000, **kwargs):
            self.batches.append(metrics_data)
            return MetricExportResult.SUCCESS

        def force_flush(self, timeout_millis=10000):
            return True

        def shutdown(self, timeout_millis=30000, **kwargs):
            self.closed = True

    monkeypatch.setattr(metrics, "_provider", None)
    monkeypatch.setattr(metrics, "OTLPMetricExporter", Exporter)
    monkeypatch.setattr(settings, "otel_enabled", False)
    monkeypatch.setattr(settings, "otel_metrics_enabled", True)
    provider = metrics.configure_metrics(service)
    assert metrics.configure_metrics(service) is provider
    metrics.record_llm_call("openai/gpt-4o-mini", "success")
    metrics.shutdown_metrics()
    exported = exporters[0]
    assert exported.closed and exported.batches
    assert exported.batches[-1].resource_metrics[0].resource.attributes["service.name"] == service


def test_disabled_metrics_never_construct_exporter(monkeypatch):
    from src.infrastructure.config import settings
    from src.infrastructure.observability import metrics

    monkeypatch.setattr(settings, "otel_metrics_enabled", False)

    def forbidden(**kwargs):
        raise AssertionError("metrics disabled must not create exporter")

    monkeypatch.setattr(metrics, "OTLPMetricExporter", forbidden)
    assert metrics.configure_metrics("tripilot-api") is None


def test_export_failure_on_shutdown_does_not_escape(monkeypatch):
    from src.infrastructure.observability import metrics

    class FailedProvider:
        def force_flush(self, **kwargs):
            raise RuntimeError("receiver unavailable")

        def shutdown(self, **kwargs):
            pass

    monkeypatch.setattr(metrics, "_provider", FailedProvider())
    metrics.shutdown_metrics()
    assert metrics._provider is None


@pytest.fixture(autouse=True)
def admitted_model_actor(monkeypatch):
    """Observability tests exercise supplier outcomes after successful admission."""
    monkeypatch.setattr(client, "get_model_quota", lambda: AsyncMock())
    with model_actor(uuid4()):
        yield


def test_shared_capacity_is_a_gauge_and_identifiers_are_not_labels(metric_reader):
    from src.infrastructure.observability.metrics import record_capacity_snapshot, record_planning_transition
    record_capacity_snapshot({"active": 3, "model": 2})
    record_capacity_snapshot({"active": 1, "model": 0})
    record_planning_transition("succeeded", queue_seconds=2, execution_seconds=4)
    metrics = metric_reader.get_metrics_data().resource_metrics[0].scope_metrics[0].metrics
    gauge = next(metric for metric in metrics if metric.name == "tripilot.capacity.current")
    assert {point.attributes["resource"]: point.value for point in gauge.data.data_points} == {"active": 1, "model": 0}
    for metric in metrics:
        for point in metric.data.data_points:
            assert not {"operation_id", "run_id", "trip_id", "user_id"}.intersection(point.attributes)
