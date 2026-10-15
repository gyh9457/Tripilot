import os

import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.resources import Resource

# Price verification uses the bundled map, never a network lookup.
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"


@pytest.fixture
def metric_reader(monkeypatch):
    from src.infrastructure.observability import metrics

    reader = InMemoryMetricReader()
    provider = MeterProvider(
        resource=Resource.create({"service.name": "tripilot-worker"}),
        metric_readers=[reader],
        views=metrics.metric_views(),
    )
    monkeypatch.setattr(metrics, "_provider", provider)
    monkeypatch.setattr(metrics, "_recorder", metrics.MetricsRecorder(provider))
    yield reader
    provider.shutdown()


@pytest.fixture(autouse=True)
def fake_external_capacity(monkeypatch):
    """Unit supplier mocks use an explicit capacity boundary, never production bypass flags."""
    from contextlib import asynccontextmanager
    from src.infrastructure.llm import client, mcp_bridge

    @asynccontextmanager
    async def permit(kind):
        yield

    monkeypatch.setattr(client, "external_permit", permit)
    monkeypatch.setattr(mcp_bridge, "external_permit", permit)
