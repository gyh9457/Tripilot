from unittest.mock import AsyncMock

import pytest


@pytest.mark.parametrize(('model', 'expected_temperature'), [
    ('openai/kimi-k3', None), ('kimi-k3', None), ('openai/other-model', 0.7),
])
async def test_request_uses_kimi_fixed_sampling_default(monkeypatch, model, expected_temperature):
    from src.infrastructure.llm import client
    completion = AsyncMock(return_value=object())
    monkeypatch.setattr(client, 'acompletion', completion)
    monkeypatch.setattr(client, 'get_model_client', lambda: None)
    await client._request(model=model, messages=[{'role': 'user', 'content': 'hello'}], temperature=0.7)
    request = completion.call_args.kwargs
    assert request.get('temperature') == expected_temperature
    if expected_temperature is None:
        assert 'temperature' not in request
