"""Build identity is shared by process telemetry without inspecting runtime Git."""

import pytest
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.infrastructure.config import Settings
from src.infrastructure.observability import metrics, tracing


def test_development_release_identity_is_explicitly_unknown(monkeypatch):
    monkeypatch.delenv("SERVICE_VERSION", raising=False)
    assert Settings(_env_file=None).service_version == "unknown"  # pyright: ignore[reportCallIssue]


@pytest.mark.parametrize("service_name", ["tripilot-api", "tripilot-worker"])
def test_trace_and_metric_resources_share_build_identity(monkeypatch, service_name):
    monkeypatch.setenv("SERVICE_VERSION", "a" * 40)
    config = Settings(_env_file=None, otel_enabled=True, otel_metrics_enabled=True)  # pyright: ignore[reportCallIssue]
    monkeypatch.setattr(tracing, "settings", config)
    monkeypatch.setattr(metrics, "settings", config)
    monkeypatch.setattr(tracing, "_configured_services", set())
    monkeypatch.setattr(metrics, "_provider", None)
    monkeypatch.setattr(metrics, "_recorder", metrics._recorder)
    monkeypatch.setattr(tracing.trace, "set_tracer_provider", lambda provider: None)
    monkeypatch.setattr(tracing.SQLAlchemyInstrumentor, "instrument", lambda *args, **kwargs: None)
    monkeypatch.setattr(tracing, "OTLPSpanExporter", lambda **kwargs: InMemorySpanExporter())
    reader = InMemoryMetricReader()
    monkeypatch.setattr(metrics, "PeriodicExportingMetricReader", lambda *args, **kwargs: reader)
    monkeypatch.setattr(metrics, "OTLPMetricExporter", lambda **kwargs: None)

    provider = tracing.configure_observability(service_name)
    assert provider is not None and metrics._provider is not None
    try:
        assert provider.resource.attributes["service.version"] == "a" * 40
        assert provider.resource.attributes["service.name"] == service_name
        assert metrics._provider._sdk_config.resource.attributes["service.version"] == "a" * 40
    finally:
        provider.shutdown()
        metrics.shutdown_metrics()
