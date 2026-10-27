from collections.abc import Mapping
from typing import Any

from opentelemetry import propagate, trace
from opentelemetry.context import Context
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

from src.infrastructure.config import settings
from src.infrastructure.observability.diagnostics import (
    RedactingSpanExporter,
    configure_diagnostics,
)
from src.infrastructure.observability.metrics import configure_metrics

TRIP_ID = "trip.id"

_configured_services: set[str] = set()


def configure_observability(service_name: str) -> TracerProvider | None:
    """Configure process tracing once; export failures never enter request flow."""
    configure_diagnostics(settings)
    configure_metrics(service_name)
    if not settings.otel_enabled or service_name in _configured_services:
        return None

    provider = TracerProvider(
        resource=Resource.create(
            {
                "service.name": service_name,
                "service.version": settings.service_version,
                "deployment.environment.name": settings.otel_environment,
            }
        ),
        sampler=ParentBased(TraceIdRatioBased(settings.otel_sample_ratio)),
    )
    provider.add_span_processor(
        BatchSpanProcessor(
            RedactingSpanExporter(OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint))
        )
    )
    trace.set_tracer_provider(provider)

    sqlalchemy = SQLAlchemyInstrumentor()
    if not sqlalchemy.is_instrumented_by_opentelemetry:
        sqlalchemy.instrument(enable_commenter=False)
    _configured_services.add(service_name)
    return provider


def inject_trace_context() -> dict[str, str]:
    carrier: dict[str, str] = {}
    propagate.inject(carrier)
    return {
        key: value
        for key, value in carrier.items()
        if key.lower() in {"traceparent", "tracestate"}
    }


def extract_trace_context(carrier: Mapping[str, Any] | None) -> Context:
    safe_carrier = {
        str(key): str(value)
        for key, value in (carrier or {}).items()
        if key.lower() in {"traceparent", "tracestate"}
    }
    return propagate.extract(safe_carrier)


def current_trace_id() -> str | None:
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return format(context.trace_id, "032x")
