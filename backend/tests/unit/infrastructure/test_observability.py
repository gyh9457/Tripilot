from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.application.model_actor import model_actor
from src.infrastructure.llm import client
from src.infrastructure.observability.generation import (
    generation_telemetry,
    record_llm_usage,
    set_generation_attributes,
)
from src.infrastructure.observability.tracing import (
    extract_trace_context,
    inject_trace_context,
)


async def test_llm_span_records_usage_and_generation_totals(monkeypatch):
    """Dropping response usage would hide token and cost totals for a trip."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(client, "tracer", provider.get_tracer("test"))

    response = SimpleNamespace(
        model="provider/model-v2",
        usage=SimpleNamespace(prompt_tokens=120, completion_tokens=45),
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="safe result", tool_calls=[]),
            )
        ],
    )

    async def fake_acompletion(**kwargs):
        return response

    monkeypatch.setattr(client, "acompletion", fake_acompletion)
    monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0125)

    with generation_telemetry() as stats:
        result = await client.llm_chat(
            [{"role": "user", "content": "secret prompt"}],
            model="gpt-4o-mini",
        )

    assert result is response
    assert (stats.llm_calls, stats.input_tokens, stats.output_tokens) == (1, 120, 45)
    assert stats.cost_usd == 0.0125
    span = exporter.get_finished_spans()[0]
    attributes = span.attributes
    assert attributes is not None
    assert attributes["gen_ai.request.model"] == "openai/gpt-4o-mini"
    assert attributes["gen_ai.response.model"] == "provider/model-v2"
    assert attributes["gen_ai.usage.input_tokens"] == 120
    assert attributes["gen_ai.usage.output_tokens"] == 45
    assert attributes["tripilot.gen_ai.cost.usd"] == 0.0125
    assert "secret prompt" not in repr(attributes)


async def test_llm_span_omits_unknown_usage_and_cost(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(client, "tracer", provider.get_tracer("test"))
    response = SimpleNamespace(
        model=None,
        usage=None,
        choices=[SimpleNamespace(finish_reason=None, message=SimpleNamespace(content="ok"))],
    )

    async def fake_acompletion(**kwargs):
        return response

    monkeypatch.setattr(client, "acompletion", fake_acompletion)

    def unknown_cost(**kwargs):
        raise ValueError("unknown model")

    monkeypatch.setattr(client, "completion_cost", unknown_cost)
    await client.llm_chat([])

    attributes = exporter.get_finished_spans()[0].attributes
    assert attributes is not None
    assert "gen_ai.usage.input_tokens" not in attributes
    assert "gen_ai.usage.output_tokens" not in attributes
    assert "tripilot.gen_ai.cost.usd" not in attributes


async def test_llm_span_accepts_input_output_token_aliases(monkeypatch):
    """A provider using Responses-style usage names must not lose token counts."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(client, "tracer", provider.get_tracer("test"))
    response = SimpleNamespace(
        model="provider/model-v2",
        usage=SimpleNamespace(input_tokens=120, output_tokens=45),
        choices=[
            SimpleNamespace(
                finish_reason="stop",
                message=SimpleNamespace(content="ok"),
            )
        ],
    )

    async def fake_acompletion(**kwargs):
        return response

    monkeypatch.setattr(client, "acompletion", fake_acompletion)
    monkeypatch.setattr(client, "completion_cost", lambda **kwargs: 0.0125)

    with generation_telemetry() as stats:
        await client.llm_chat([])

    attributes = exporter.get_finished_spans()[0].attributes
    assert attributes is not None
    assert attributes["gen_ai.usage.input_tokens"] == 120
    assert attributes["gen_ai.usage.output_tokens"] == 45
    assert (stats.input_tokens, stats.output_tokens) == (120, 45)


def test_generation_summary_omits_unknown_output_tokens():
    """Missing provider usage must not be reported as a real zero-token output."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    tracer = provider.get_tracer("test")

    with tracer.start_as_current_span("trip.generation") as span:
        with generation_telemetry() as stats:
            record_llm_usage(input_tokens=120, output_tokens=None, cost_usd=None)
        set_generation_attributes(span, stats)

    attributes = exporter.get_finished_spans()[0].attributes
    assert attributes is not None
    assert attributes["tripilot.gen_ai.input_tokens"] == 120
    assert "tripilot.gen_ai.output_tokens" not in attributes


def test_w3c_carrier_restores_parent_trace():
    provider = TracerProvider()
    tracer = provider.get_tracer("test")
    with tracer.start_as_current_span("producer", context=None) as producer:
        carrier = inject_trace_context()

    with tracer.start_as_current_span(
        "consumer", context=extract_trace_context(carrier)
    ) as consumer:
        assert consumer.get_span_context().trace_id == producer.get_span_context().trace_id


@pytest.fixture(autouse=True)
def admitted_model_actor(monkeypatch):
    """Observability tests exercise supplier outcomes after successful admission."""
    monkeypatch.setattr(client, "get_model_quota", lambda: AsyncMock())
    with model_actor(uuid4()):
        yield
