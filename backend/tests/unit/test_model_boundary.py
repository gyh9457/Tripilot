import sys
from datetime import UTC
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from src.infrastructure.llm import client


@pytest.mark.parametrize('helper', ['complete', 'chat'])
async def test_long_context_and_tools_reach_supplier_unchanged(monkeypatch, helper):
    from litellm import ModelResponse

    from src.application.model_actor import model_actor
    actor = uuid4()
    quota = AsyncMock()
    provider = AsyncMock(return_value=ModelResponse(choices=[{
        'message': {'role': 'assistant', 'content': 'ok'},
        'finish_reason': 'stop',
    }]))
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)
    monkeypatch.setattr(client, 'acompletion', provider)
    system = '系统上下文' * 10000
    user = '用户需求' * 10000
    messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}]
    tools = [{'type': 'function', 'function': {
        'name': 'maps_text_search', 'description': '地图工具说明' * 10000,
        'parameters': {'type': 'object', 'properties': {}},
    }}]
    with model_actor(actor):
        if helper == 'complete':
            assert await client.llm_complete(system, user) == 'ok'
        else:
            messages.append({'role': 'tool', 'tool_call_id': 'map-call',
                             'content': '完整地图查询结果' * 10000})
            await client.llm_chat(messages, tools=tools)
    quota.consume.assert_awaited_once_with(actor)
    provider.assert_awaited_once()
    assert provider.await_args is not None
    sent = provider.await_args.kwargs
    assert sent['messages'] == messages
    assert sent.get('tools') == (tools if helper == 'chat' else None)


async def test_missing_actor_rejects_before_supplier(monkeypatch):
    from src.domain.exceptions import ModelActorRequiredError
    provider = AsyncMock()
    monkeypatch.setattr(client, 'acompletion', provider)
    with pytest.raises(ModelActorRequiredError):
        await client.llm_complete('system', 'user')
    provider.assert_not_called()


async def test_unconfigured_model_rejects_before_quota(monkeypatch):
    from src.application.model_actor import model_actor
    from src.domain.exceptions import ModelUnavailableError
    quota = AsyncMock()
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)
    with model_actor(uuid4()), pytest.raises(ModelUnavailableError):
        await client.llm_complete('s', 'u', model='arbitrary')
    quota.consume.assert_not_called()


async def test_paid_dependency_binds_and_resets_actor(monkeypatch):
    from starlette.requests import Request

    from src.application.model_actor import current_model_actor
    from src.domain.entities.user import User
    from src.domain.exceptions import ModelActorRequiredError
    from src.presentation.dependencies import get_paid_user
    user = User(email='actor@example.com', hashed_password='hash')
    dependency = get_paid_user(Request({'type': 'http', 'client': ('127.0.0.1', 1)}), user, AsyncMock())
    try:
        assert await anext(dependency) == user
        assert current_model_actor() == user.id
    finally:
        await dependency.aclose()
    with pytest.raises(ModelActorRequiredError):
        current_model_actor()


async def test_graph_refusal_is_not_retried_or_fallback(monkeypatch):
    from datetime import date

    from src.domain.entities.trip import Trip
    from src.domain.exceptions import ModelQuotaUnavailableError
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences
    from src.infrastructure.llm import graph
    refusal = ModelQuotaUnavailableError('unavailable')
    complete = AsyncMock(side_effect=refusal)
    monkeypatch.setattr(client, 'llm_chat', complete)
    trip = Trip(user_id=uuid4(), destination=Destination(city='杭州', country='中国'), date_range=DateRange(date(2026, 10, 14), date(2026, 10, 15)), preferences=TravelPreferences())
    with pytest.raises(ModelQuotaUnavailableError):
        await graph.plan_itinerary(trip)
    assert complete.await_count == 1


def test_generation_failure_does_not_publish_provider_details():
    from src.application.use_cases.trip_use_cases import _summarize_exception
    assert 'sk-secret' not in _summarize_exception(RuntimeError('provider api_key=sk-secret'))


async def test_usage_http_personal_contract(monkeypatch):
    from datetime import datetime

    from httpx import ASGITransport, AsyncClient

    from src.domain.entities.user import User
    from src.infrastructure.model_quota import get_model_quota
    from src.presentation.app import create_app
    from src.presentation.dependencies import get_current_user
    user = User(email='usage@example.com', hashed_password='hash')
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    quota = AsyncMock()
    quota.usage.return_value = {'used': 7, 'limit': 1000, 'remaining': 993, 'reset_at': datetime(2026, 10, 14, tzinfo=UTC)}
    app.dependency_overrides[get_model_quota] = lambda: quota
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as http:
        response = await http.get('/api/v1/usage/me?user_id=other')
    assert response.status_code == 200
    assert response.json() == {'used': 7, 'limit': 1000, 'remaining': 993, 'reset_at': '2026-10-14T00:00:00Z'}
    quota.usage.assert_awaited_once_with(user.id)


async def test_eval_refuses_timeout_above_boundary():
    from evals.planning.cases import load_cases
    from evals.planning.runner import run_suite
    with pytest.raises(ValueError, match='120'):
        await run_suite(load_cases(), mode='model', request_timeout_seconds=121)


async def test_configured_provider_alias_is_admitted(monkeypatch):
    from src.application.model_actor import model_actor
    quota = AsyncMock()
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)
    with model_actor(uuid4()):
        assert await client._admit('openai/gpt-4o-mini') == 'openai/gpt-4o-mini'
    quota.consume.assert_awaited_once()


async def test_eval_admission_refusal_escapes_without_fallback(monkeypatch):
    from evals.planning.cases import load_cases
    from evals.planning.runner import run_suite
    from src.application.model_actor import model_actor
    from src.domain.exceptions import ModelQuotaUnavailableError
    provider = AsyncMock(side_effect=ModelQuotaUnavailableError('safe'))
    monkeypatch.setattr(client, 'llm_chat', provider)
    with model_actor(uuid4()), pytest.raises(ModelQuotaUnavailableError):
        await run_suite(load_cases()[:1], mode='model')
    assert provider.await_count == 1


async def test_worker_actor_is_bound_and_reset_on_failure(monkeypatch):
    from contextlib import asynccontextmanager

    from src.application.model_actor import current_model_actor
    from src.domain.exceptions import ModelActorRequiredError
    from src.infrastructure.jobs import tasks
    actor = uuid4()

    async def fail(*args, **kwargs):
        assert current_model_actor() == actor
        raise RuntimeError('worker failure')

    monkeypatch.setattr(tasks, '_durable_generate', fail)
    with pytest.raises(RuntimeError, match='worker failure'):
        await tasks.generate_itinerary(AsyncMock(), str(uuid4()), str(actor), run_id=str(uuid4()))
    with pytest.raises(ModelActorRequiredError):
        current_model_actor()


@pytest.mark.parametrize('failure', [RuntimeError('private DB connection'), TimeoutError('private DB timeout')])
async def test_quota_fault_is_closed_and_sanitized(failure):
    from src.domain.exceptions import ModelQuotaUnavailableError
    from src.infrastructure.model_quota import ModelQuota

    factory = Mock(side_effect=failure)

    quota = ModelQuota(factory, user_limit=1, global_limit=1)
    for operation in [quota.consume, quota.usage]:
        with pytest.raises(ModelQuotaUnavailableError) as refused:
            await operation(uuid4())
        assert 'private DB' not in str(refused.value)


@pytest.mark.parametrize('error_type,status,code', [
    ('ModelActorRequiredError', 401, 'model_actor_required'),
    ('ModelAccountInactiveError', 403, 'model_account_inactive'),
    ('ModelUnavailableError', 503, 'model_unavailable'),
    ('ModelQuotaUnavailableError', 503, 'model_quota_unavailable'),
    ('ModelQuotaExceededError', 429, 'model_quota_exceeded'),
])
async def test_api_actor_and_actionable_refusal_contract(error_type, status, code):
    from datetime import UTC, datetime

    from httpx import ASGITransport, AsyncClient

    from src.application.model_actor import current_model_actor
    from src.domain import exceptions
    from src.domain.entities.user import User
    from src.domain.exceptions import ModelActorRequiredError
    from src.presentation.app import create_app
    from src.presentation.dependencies import (
        get_current_user,
        get_rate_limiter,
        get_requirement_use_cases,
    )
    user = User(email='route@example.com', hashed_password='hash')
    reset = datetime(2026, 10, 14, tzinfo=UTC)
    refusal = (exceptions.ModelQuotaExceededError(reset, 60) if status == 429
               else getattr(exceptions, error_type)('safe actionable message'))

    async def parse(text, **kwargs):
        assert current_model_actor() == user.id
        raise refusal

    use_case = AsyncMock()
    use_case.parse.side_effect = parse
    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_rate_limiter] = lambda: AsyncMock()
    app.dependency_overrides[get_requirement_use_cases] = lambda: use_case
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as http:
        response = await http.post('/api/v1/trips/parse', json={'text': '杭州'},
                                   headers={'Origin': 'http://localhost:3000', 'Idempotency-Key': str(uuid4())})
    assert response.status_code == status
    assert response.json()['error'] == code
    if status == 429:
        assert response.headers['Retry-After'] == '60'
        assert response.json()['reset_at'] == reset.isoformat()
    use_case.parse.assert_awaited_once()
    with pytest.raises(ModelActorRequiredError):
        current_model_actor()


async def test_actor_context_isolated_between_concurrent_tasks():
    import asyncio

    from src.application.model_actor import current_model_actor, model_actor
    actors = [uuid4(), uuid4()]

    async def work(actor):
        with model_actor(actor):
            await asyncio.sleep(0)
            assert current_model_actor() == actor
            with model_actor(uuid4()):
                await asyncio.sleep(0)
            assert current_model_actor() == actor

    await asyncio.gather(*(work(actor) for actor in actors))


async def test_entire_supplier_operation_has_120_second_deadline(monkeypatch):
    import asyncio

    from src.application.model_actor import model_actor
    timeout = asyncio.timeout
    durations = []
    quota = AsyncMock()

    def shortened_timeout(duration):
        durations.append(duration)
        return timeout(0.01)

    async def slow_supplier(**kwargs):
        assert kwargs['timeout'] == 120
        await asyncio.sleep(0.1)

    monkeypatch.setattr(client.asyncio, 'timeout', shortened_timeout)
    monkeypatch.setattr(client, 'acompletion', slow_supplier)
    monkeypatch.setattr(client, 'get_model_quota', lambda: quota)
    with model_actor(uuid4()), pytest.raises(TimeoutError):
        await client.llm_complete('system', 'user')
    assert durations == [120]
    quota.consume.assert_awaited_once()


@pytest.mark.parametrize('arguments,expected', [
    ([], '--actor'),
    (['--actor', '00000000-0000-0000-0000-000000000001', '--request-timeout', '121'], '120'),
])
def test_real_eval_cli_rejects_missing_actor_and_long_timeout(monkeypatch, capsys, tmp_path, arguments, expected):
    from evals.planning import run
    monkeypatch.setenv('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1:9/test')
    monkeypatch.setattr(sys, 'argv', ['eval', 'run', '--mode', 'model', '--output', str(tmp_path / 'out.json'), *arguments])
    with pytest.raises(SystemExit) as stopped:
        run.main()
    assert stopped.value.code == 2
    assert expected in capsys.readouterr().err


def test_real_eval_cli_requires_explicit_database(monkeypatch, capsys, tmp_path):
    from evals.planning import run
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setattr(sys, 'argv', ['eval', 'run', '--mode', 'model', '--actor', str(uuid4()), '--output', str(tmp_path / 'out.json')])
    with pytest.raises(SystemExit):
        run.main()
    assert 'exported DATABASE_URL' in capsys.readouterr().err


def test_real_eval_cli_selected_settings_apply_to_quota(monkeypatch, tmp_path):
    from evals.planning import run
    from src.application.model_actor import current_model_actor
    actor = uuid4()
    environment = tmp_path / 'eval.env'
    environment.write_text('MODEL_USER_DAILY_LIMIT=3\nMODEL_GLOBAL_DAILY_LIMIT=4\n')
    monkeypatch.delenv('MODEL_USER_DAILY_LIMIT', raising=False)
    monkeypatch.delenv('MODEL_GLOBAL_DAILY_LIMIT', raising=False)
    monkeypatch.setenv('DATABASE_URL', 'postgresql+asyncpg://test:test@127.0.0.1:9/test')
    monkeypatch.setattr(sys, 'argv', ['eval', 'run', '--mode', 'model', '--actor', str(actor), '--env-file', str(environment), '--output', str(tmp_path / 'out.json')])

    async def suite(*args, **kwargs):
        assert current_model_actor() == actor
        assert run.client.settings.model_user_daily_limit == 3
        assert run.model_quota.settings.model_user_daily_limit == 3
        assert run.model_quota.settings.model_global_daily_limit == 4
        assert kwargs['request_timeout_seconds'] == 120
        return {'cases': []}

    monkeypatch.setattr(run, 'run_suite', suite)
    monkeypatch.setattr(run, 'write_report', lambda *args: None)
    run.main()


@pytest.mark.parametrize("ending", ["empty", "cancelled", "timeout"])
async def test_incomplete_planning_stream_does_not_report_completion(monkeypatch, ending, trace_recorder):
    import asyncio
    from contextlib import asynccontextmanager

    from litellm import ModelResponseStream

    from src.infrastructure.llm.plan_preview import plan_preview

    @asynccontextmanager
    async def permit(_):
        yield

    tracer, exporter = trace_recorder
    monkeypatch.setattr(client, "tracer", tracer)
    monkeypatch.setattr(client, "external_permit", permit)
    monkeypatch.setattr(client, "_admit", AsyncMock(return_value="test"))
    errors = {"empty": RuntimeError, "cancelled": asyncio.CancelledError, "timeout": TimeoutError}

    async def chunks():
        if ending == "empty":
            return
        yield ModelResponseStream(model="test", choices=[
            {"index": 0, "delta": {"content": " ", "reasoning_content": "PRIVATE_REASONING"}}])
        raise errors[ending]()

    monkeypatch.setattr(client, "_request", AsyncMock(return_value=chunks()))
    publish = AsyncMock()
    with plan_preview(publish), pytest.raises(errors[ending]):
        await client.llm_chat([{"role": "user", "content": "PRIVATE_PROMPT"}])

    publish.assert_not_awaited()
    [span] = exporter.get_finished_spans()
    assert [event.name for event in span.events] == ["planning.stream.request_started"]
    assert "PRIVATE_REASONING" not in span.to_json()
    assert "PRIVATE_PROMPT" not in span.to_json()
