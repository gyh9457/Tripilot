import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from src.infrastructure.llm import client


@pytest.fixture
def boundary(monkeypatch):
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(client, 'tracer', provider.get_tracer('test'))
    monkeypatch.setattr(client, '_admit', AsyncMock(return_value='openai/test'))
    monkeypatch.setattr(client, 'get_model_client', lambda: object())
    return exporter


@pytest.mark.parametrize('error', [TimeoutError(), asyncio.CancelledError()])
async def test_failed_call_keeps_identity_without_forwarding_metadata(boundary, monkeypatch, error):
    from src.infrastructure.llm.prompt_tracking import PromptCall, collect_prompt_calls
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    async def request(**kwargs):
        assert 'prompt_tracking' not in kwargs
        assert kwargs['messages'] == [{'role': 'user', 'content': 'private user input'}]
        raise error

    monkeypatch.setattr(client, 'acompletion', request)
    identity = get_prompt_identity('trip_plan')
    with collect_prompt_calls() as calls, pytest.raises(type(error)):
        await client.llm_chat([{'role': 'user', 'content': 'private user input'}],
                              prompt_tracking=PromptCall(identity, 'validation_repair'))
    attrs = boundary.get_finished_spans()[0].attributes
    assert attrs['tripilot.prompt.id'] == 'trip_plan'
    assert attrs['tripilot.prompt.digest'] == identity.digest
    assert attrs['tripilot.prompt.stage'] == 'validation_repair'
    assert attrs['gen_ai.request.model'] == 'openai/test'
    assert attrs['gen_ai.request.temperature'] == 0.7
    assert calls[0]['prompt_id'] == 'trip_plan'
    assert calls[0]['call_index'] == 1
    assert 'private user input' not in repr(calls) + repr(attrs)


async def test_untracked_compatibility_call_and_kimi_sampling(boundary, monkeypatch):
    from src.infrastructure.llm.prompt_tracking import collect_prompt_calls

    monkeypatch.setattr(client, '_admit', AsyncMock(return_value='openai/kimi-k3'))
    monkeypatch.setattr(client, 'acompletion', AsyncMock(return_value=SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content='ok'), finish_reason='stop')],
        usage=None, model=None)))
    monkeypatch.setattr(client, 'completion_cost', lambda **kwargs: None)
    with collect_prompt_calls() as calls:
        assert await client.llm_complete('fixed instructions', 'private input') == 'ok'
    attrs = boundary.get_finished_spans()[0].attributes
    assert attrs['tripilot.prompt.status'] == 'untracked'
    assert 'tripilot.prompt.digest' not in attrs
    assert 'gen_ai.request.temperature' not in attrs
    assert calls[0]['status'] == 'untracked'


async def test_parallel_case_collectors_are_isolated():
    from src.infrastructure.llm.prompt_tracking import collect_prompt_calls, observe_prompt_call
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    async def case(prompt_id):
        with collect_prompt_calls() as calls:
            await asyncio.sleep(0)
            observe_prompt_call(None, get_prompt_identity(prompt_id), 'initial', None, 'openai/test')
            await asyncio.sleep(0)
            return calls

    first, second = await asyncio.gather(case('trip_plan'), case('trip_revision'))
    assert [call['prompt_id'] for call in first] == ['trip_plan']
    assert [call['prompt_id'] for call in second] == ['trip_revision']


def test_observer_attribute_failure_does_not_break_call_collection():
    from src.infrastructure.llm.prompt_tracking import collect_prompt_calls, observe_prompt_call
    from src.infrastructure.llm.prompt_versions import get_prompt_identity

    class UnavailableSpan:
        def set_attribute(self, *args):
            raise RuntimeError('observer unavailable')

    with collect_prompt_calls() as calls:
        observe_prompt_call(UnavailableSpan(), get_prompt_identity('requirement_parse'),
                            'initial', None, 'openai/test')
    assert calls[0]['prompt_id'] == 'requirement_parse'
