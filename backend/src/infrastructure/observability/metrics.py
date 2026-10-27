"""Process metrics, recorded independently of trace sampling and generation summaries."""

import logging
from collections.abc import Generator
from contextlib import contextmanager
from time import perf_counter

from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.metrics import MeterProvider as APIMeterProvider
from opentelemetry.metrics import NoOpMeterProvider
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import Resource

from src.infrastructure.config import settings
from src.infrastructure.observability.errors import classify_error

logger = logging.getLogger(__name__)


def metric_views() -> list[View]:
    return [
        View(
            instrument_name="http.server.*",
            attribute_keys={"http.method", "http.status_code", "http.request.method", "http.response.status_code"},
        ),
        View(
            instrument_name="tripilot.planning.duration",
            aggregation=ExplicitBucketHistogramAggregation(
                boundaries=(1, 5, 10, 30, 60, 120, 300, 600, 1200),
            ),
        ),
    ]


class MetricsRecorder:
    def __init__(self, provider: APIMeterProvider) -> None:
        meter = provider.get_meter("tripilot")
        self.capacity_current = meter.create_gauge("tripilot.capacity.current", unit="{work}")
        self.planning_admissions = meter.create_counter("tripilot.planning.admissions", unit="{operation}")
        self.planning_transitions = meter.create_counter("tripilot.planning.transitions", unit="{operation}")
        self.planning_cancel_duration = meter.create_histogram("tripilot.planning.cancel_duration", unit="s")
        self.planning_queue_duration = meter.create_histogram("tripilot.planning.queue_duration", unit="s")
        self.planning_execution_duration = meter.create_histogram("tripilot.planning.execution_duration", unit="s")
        self.planning_started = meter.create_counter("tripilot.planning.started", unit="{task}")
        self.planning_completed = meter.create_counter("tripilot.planning.completed", unit="{task}")
        self.planning_duration = meter.create_histogram("tripilot.planning.duration", unit="s")
        self.llm_calls = meter.create_counter("tripilot.llm.calls", unit="{call}")
        self.llm_tokens = meter.create_counter("tripilot.llm.tokens", unit="{token}")
        self.llm_cost = meter.create_counter("tripilot.llm.estimated_cost", unit="usd")
        self.llm_cost_unknown = meter.create_counter("tripilot.llm.cost_unknown", unit="{call}")
        self.llm_usage_missing = meter.create_counter("tripilot.llm.usage_missing", unit="{call}")
        self.mcp_calls = meter.create_counter("tripilot.mcp.calls", unit="{call}")
        self.mcp_retries = meter.create_counter("tripilot.mcp.retries", unit="{retry}")
        self.mcp_duration = meter.create_histogram("tripilot.mcp.duration", unit="s")


_provider: MeterProvider | None = None
_recorder = MetricsRecorder(NoOpMeterProvider())


def configure_metrics(service_name: str) -> MeterProvider | None:
    global _provider, _recorder
    if not settings.otel_metrics_enabled:
        return None
    if _provider is None:
        reader = PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=settings.otel_exporter_otlp_metrics_endpoint, timeout=5),
            export_interval_millis=settings.otel_metric_export_interval,
            export_timeout_millis=5000,
        )
        _provider = MeterProvider(
            resource=Resource.create({
                "service.name": service_name,
                "service.version": settings.service_version,
                "deployment.environment.name": settings.otel_environment,
            }),
            metric_readers=[reader],
            views=metric_views(),
        )
        _recorder = MetricsRecorder(_provider)
    return _provider


def get_metrics_provider() -> APIMeterProvider:
    return _provider or NoOpMeterProvider()


def shutdown_metrics() -> None:
    global _provider, _recorder
    if _provider is not None:
        try:
            try:
                _provider.force_flush(timeout_millis=5000)
            finally:
                _provider.shutdown(timeout_millis=5000)
        except Exception:  # noqa: BLE001 - Telemetry failure must not interrupt shutdown.
            logger.warning("Metrics shutdown export failed")
        finally:
            _provider = None
            _recorder = MetricsRecorder(NoOpMeterProvider())


def _model_label(model: str) -> str:
    configured = settings.llm_model
    if "/" not in configured:
        configured = f"openai/{configured}"
    return model if model == configured else "other"


def record_llm_call(model: str, result: str, error_type: str = "none") -> None:
    _recorder.llm_calls.add(1, {"model": _model_label(model), "result": result, "error_type": error_type})


def record_llm_response(
    model: str, input_tokens: int | None, output_tokens: int | None,
    cost: float | None, unknown_reason: str | None,
) -> None:
    attributes = {"model": _model_label(model)}
    for direction, count in (("input", input_tokens), ("output", output_tokens)):
        token_attributes = {**attributes, "direction": direction}
        if count is None:
            _recorder.llm_usage_missing.add(1, token_attributes)
        else:
            _recorder.llm_tokens.add(count, token_attributes)
    if unknown_reason is not None:
        _recorder.llm_cost_unknown.add(1, {**attributes, "reason": unknown_reason})
    elif cost is not None:
        _recorder.llm_cost.add(cost, attributes)


class PlanningMetrics:
    def __init__(self) -> None:
        self.started: float | None = None
        self.finished = False
        self.result = "failure"
        self.error_type = "internal"

    def start(self) -> None:
        self.started = perf_counter()
        _recorder.planning_started.add(1)

    def finish(self, result: str, error_type: str = "none") -> None:
        if self.started is None or self.finished:
            return
        self.result, self.error_type = result, error_type
        self.finished = True
        attributes = {"result": result, "error_type": error_type}
        _recorder.planning_completed.add(1, attributes)
        _recorder.planning_duration.record(perf_counter() - self.started, attributes)


@contextmanager
def planning_metrics() -> Generator[PlanningMetrics]:
    observation = PlanningMetrics()
    try:
        yield observation
    except BaseException as exc:
        if observation.result != "success":
            observation.error_type = classify_error(exc)
        raise
    finally:
        observation.finish(observation.result, observation.error_type)


def record_mcp_result(
    result: str, error_type: str, duration: float, *, requested: bool = False,
) -> None:
    attributes = {"result": result, "error_type": error_type, "requested": requested}
    _recorder.mcp_calls.add(1, attributes)
    _recorder.mcp_duration.record(duration, attributes)


def record_mcp_retry() -> None:
    _recorder.mcp_retries.add(1, {"reason": "rate_limited"})



def record_capacity_snapshot(snapshot: dict[str, int]) -> None:
    try:
        for resource, value in snapshot.items():
            _recorder.capacity_current.set(value, {"resource": resource})
    except Exception:  # noqa: BLE001 - Diagnostic failures cannot alter committed capacity or operation state.
        logger.warning("Capacity metric unavailable")


def record_planning_admission(result: str, reason: str = "none") -> None:
    try:
        _recorder.planning_admissions.add(1, {"result": result, "reason": reason})
    except Exception:  # noqa: BLE001 - Diagnostic failures cannot alter committed capacity or operation state.
        logger.warning("Admission metric unavailable")


def record_planning_transition(state: str, *, queue_seconds=None, execution_seconds=None, cancel_seconds=None) -> None:
    try:
        attributes = {"state": state}
        _recorder.planning_transitions.add(1, attributes)
        if cancel_seconds is not None:
            _recorder.planning_cancel_duration.record(max(0, cancel_seconds), {"reason": "user"})
        if queue_seconds is not None:
            _recorder.planning_queue_duration.record(max(0, queue_seconds), attributes)
        if execution_seconds is not None:
            _recorder.planning_execution_duration.record(max(0, execution_seconds), attributes)
    except Exception:  # noqa: BLE001 - Diagnostic failures cannot alter committed capacity or operation state.
        logger.warning("Planning transition metric unavailable")
