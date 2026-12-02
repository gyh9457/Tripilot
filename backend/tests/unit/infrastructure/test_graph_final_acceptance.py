"""Offline regressions for date structure, bounded repair and failure origin."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domain.entities.trip import Trip
from src.domain.exceptions import ModelAdmissionError, PlanningAdmissionError
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.planning_context import PlanningContext
from src.infrastructure.llm import graph
from src.infrastructure.llm.knowledge import KnowledgeBundle
from tests.map_tools import execution, schemas


def _trip(end_day=26):
    return Trip(uuid4(), Destination('厦门', '中国'),
                DateRange(date(2026, 10, 26), date(2026, 10, end_day)))


def _candidate(days=None):
    return json.dumps({'days': days if days is not None else [
        {'date': '2026-10-26', 'items': [{'name': '海边散步'}]}]}, ensure_ascii=False)


def _response(content='', tools=None):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content=content, tool_calls=tools))])


def _tool():
    return SimpleNamespace(id='map-1', function=SimpleNamespace(
        name='maps_text_search', arguments='{"keywords":"海边"}'))


def _state(context: PlanningContext | None = None) -> graph.PlanState:
    return {'trip': _trip(), 'user_prompt': '带老人游厦门，少走路', 'plan': None,
            'errors': [], 'attempts': 0, 'messages': None, 'context': context,
            'progress': None, 'knowledge': KnowledgeBundle({}, False), 'knowledge_query': ''}


def _map(monkeypatch, session=None, failure_at=None):
    @asynccontextmanager
    async def open_session():
        if failure_at == 'enter':
            raise TimeoutError('map enter')
        yield session
        if failure_at == 'exit':
            raise TimeoutError('map exit')
    monkeypatch.setattr(graph.amap_bridge, 'open_session', open_session)


@pytest.mark.parametrize('repaired', [False, True])
async def test_malformed_date_uses_bounded_graph_feedback_without_losing_context(monkeypatch, repaired):
    _map(monkeypatch)
    evidence = KnowledgeBundle({'2026-10-26': []})
    gather = AsyncMock(return_value=evidence)
    monkeypatch.setattr(graph, 'gather_knowledge', gather)
    malformed = _candidate([{'date': '2026/10/26', 'items': [{'name': '海边散步'}]}])
    supplied = []

    async def chat(messages, *, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        return _response(_candidate() if repaired and len(supplied) == 2 else malformed)

    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext(history=(), trip_summary=None, latest_user_text='带老人游厦门，少走路')
    if repaired:
        result, _ = await graph.plan_itinerary(_trip(), context)
        assert result.days[0].date == '2026-10-26'
    else:
        with pytest.raises(graph.ItineraryPlanError, match='日期'):
            await graph.plan_itinerary(_trip(), context)
    assert len(supplied) == 2
    assert gather.await_count == 1
    repair = str(supplied[1])
    assert '日期格式无效' in repair
    assert '2026/10/26' in repair
    assert '完整日期列表：2026-10-26' in repair
    assert '带老人游厦门，少走路' in repair
    assert evidence.prompt in '\n'.join(str(message.get('content', '')) for message in supplied[1])


@pytest.mark.parametrize('with_context', [False, True])
async def test_extra_empty_day_is_candidate_error_and_repair_keeps_request_and_evidence(
        monkeypatch, with_context):
    """The bad two-day candidate must reach bounded repair, not alter retrieval."""
    invalid = _candidate([{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
                          {'date': '2026-10-27', 'items': []}])
    supplied = []
    evidence = KnowledgeBundle({'2026-10-26': []})
    gather = AsyncMock(return_value=evidence)
    monkeypatch.setattr(graph, 'gather_knowledge', gather)
    session = SimpleNamespace(list_tools=AsyncMock(return_value=schemas()),
                              execute_tool=AsyncMock(return_value=execution('真实地图结果')))
    _map(monkeypatch, session)

    async def chat(messages, *, tools=None, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        return [_response(tools=[_tool()]), _response(invalid),
                _response(_candidate())][len(supplied) - 1]

    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext(history=(), trip_summary=None, latest_user_text='带老人游厦门，少走路') if with_context else None
    result, _ = await graph.plan_itinerary(_trip(), context)
    assert len(result.days) == 1 and result.days[0].date == '2026-10-26'
    assert len(supplied) == 3
    assert gather.await_count == 1
    assert session.list_tools.await_count == session.execute_tool.await_count == 1
    for request in (supplied[0], supplied[-1]):
        text = '\n'.join(str(message.get('content', '')) for message in request)
        assert '完整日期列表：2026-10-26' in text
        assert '恰好 1 天' in text
        assert '每天至少安排 1 个地点' in text
        assert evidence.prompt in text
    assert '真实地图结果' in str(supplied[-1])
    assert '实际输出了 2 天' in str(supplied[-1])
    assert '没有任何安排' in str(supplied[-1])
    if with_context:
        assert '带老人游厦门，少走路' in str(supplied[-1])


async def test_multiday_first_and_repair_prompts_list_every_required_date(monkeypatch):
    supplied = []
    _map(monkeypatch)
    monkeypatch.setattr(graph, 'gather_knowledge', AsyncMock(return_value=KnowledgeBundle({}, False)))

    async def complete(system, prompt):
        supplied.append(prompt)
        return 'not json'

    async def chat(messages, *, prompt_tracking=None):
        supplied.append('\n'.join(m['content'] for m in messages))
        return _response('not json')

    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    with pytest.raises(graph.ItineraryPlanError):
        await graph.plan_itinerary(_trip(28))
    assert len(supplied) == 2
    for prompt in supplied:
        assert '完整日期列表：2026-10-26、2026-10-27、2026-10-28' in prompt
        assert '恰好 3 天' in prompt


@pytest.mark.parametrize('days', [
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-27', 'items': []}],
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-27', 'items': [{'name': '公园'}]}],
    [{'date': '2026-10-27', 'items': [{'name': '海边散步'}]}],
    [],
])
async def test_invalid_structure_stays_rejected_after_two_attempts(monkeypatch, days):
    _map(monkeypatch)
    monkeypatch.setattr(graph, 'gather_knowledge', AsyncMock(return_value=KnowledgeBundle(
        {'2026-10-26': []})))
    complete = AsyncMock(return_value=_candidate(days))
    chat = AsyncMock(return_value=_response(_candidate(days)))
    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    with pytest.raises(graph.ItineraryPlanError):
        await graph.plan_itinerary(_trip())
    assert complete.await_count == 0
    assert chat.await_count == 2


@pytest.mark.parametrize('phase', ['no_map', 'no_tools', 'first_model', 'after_tool', 'fuse_model', 'model_and_exit'])
@pytest.mark.parametrize('with_context', [False, True])
async def test_model_timeout_escapes_once_without_map_misclassification(
        monkeypatch, phase, with_context):
    failure = TimeoutError('model timeout')
    session = SimpleNamespace(list_tools=AsyncMock(return_value=[] if phase == 'no_tools' else schemas()),
                              execute_tool=AsyncMock(return_value=execution('' if phase == 'fuse_model' else '地图结果')))
    _map(monkeypatch, None if phase == 'no_map' else session,
         failure_at='exit' if phase == 'model_and_exit' else None)
    fallback = AsyncMock()
    monkeypatch.setattr(graph, 'fallback', fallback)
    complete = AsyncMock(side_effect=failure)
    calls = 0

    async def chat(messages, *, tools=None, prompt_tracking=None):
        nonlocal calls
        calls += 1
        if phase == 'after_tool' and calls == 1:
            return _response(tools=[_tool()])
        if phase == 'fuse_model' and calls <= 2:
            return _response(tools=[_tool()])
        raise failure

    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext(history=(), trip_summary=None, latest_user_text='少走路') if with_context else None
    with pytest.raises(TimeoutError) as raised:
        await graph._generate(_state(context))
    assert raised.value is failure
    expected_calls = {'no_map': 1, 'no_tools': 1, 'first_model': 1,
                      'after_tool': 2, 'fuse_model': 3, 'model_and_exit': 1}[phase]
    assert calls + complete.await_count == expected_calls
    assert fallback.await_count == (phase in {'no_map', 'no_tools', 'fuse_model'})


@pytest.mark.parametrize('phase', ['enter', 'list', 'tool', 'exit'])
async def test_actual_map_timeout_has_one_fallback_without_tool_retry(monkeypatch, phase):
    session = SimpleNamespace(list_tools=AsyncMock(return_value=schemas()),
                              execute_tool=AsyncMock(return_value=execution('地图结果')))
    if phase == 'list':
        session.list_tools.side_effect = TimeoutError('map list')
    elif phase == 'tool':
        session.execute_tool.side_effect = TimeoutError('map tool')
    _map(monkeypatch, session, failure_at=phase)
    chat = AsyncMock(side_effect=[_response(tools=[_tool()]), _response(_candidate())]
                     if phase == 'tool' else None, return_value=_response(_candidate()))
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    complete = AsyncMock(return_value=_candidate())
    fallback = AsyncMock()
    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph, 'fallback', fallback)
    result = await graph._generate(_state())
    assert result['plan'] is not None
    assert result['attempts'] == 1
    assert fallback.await_count == 1
    assert complete.await_count == 0
    assert chat.await_count == (2 if phase in {"tool", "exit"} else 1)
    assert session.execute_tool.await_count == (phase == 'tool')


@pytest.mark.parametrize('failure', [ModelAdmissionError('denied'),
                                     PlanningAdmissionError('operation_cancelled'),
                                     asyncio.CancelledError()])
@pytest.mark.parametrize('origin', ['model', 'map'])
async def test_admission_and_cancellation_never_trigger_map_fallback(monkeypatch, failure, origin):
    session = SimpleNamespace(list_tools=AsyncMock(return_value=schemas()),
                              execute_tool=AsyncMock(side_effect=failure))
    _map(monkeypatch, session)
    chat = AsyncMock(side_effect=failure) if origin == 'model' else AsyncMock(
        return_value=_response(tools=[_tool()]))
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    complete = AsyncMock(return_value=_candidate())
    fallback = AsyncMock()
    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph, 'fallback', fallback)
    with pytest.raises(type(failure)) as raised:
        await graph._generate(_state())
    assert raised.value is failure
    assert fallback.await_count == complete.await_count == 0


@pytest.mark.parametrize('with_context', [False, True])
async def test_no_map_supplier_prompt_marks_unverified_suggestions(monkeypatch, with_context):
    _map(monkeypatch)
    supplied = []

    async def complete(system, prompt):
        supplied.append(system + prompt)
        return _candidate()

    async def chat(messages, *, prompt_tracking=None):
        supplied.append(str(messages))
        return _response(_candidate())

    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext(history=(), trip_summary=None, latest_user_text='少走路') if with_context else None
    await graph._generate(_state(context))
    assert len(supplied) == 1
    assert all(text in supplied[0] for text in (
        '地图查询工具当前不可用', '餐厅', '线路耗时', '船班', '日落时刻',
        '专项设施营业时间', '估计', '待确认', '不得编造'))


@pytest.mark.parametrize('days', [
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]}],
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-26', 'items': [{'name': '公园'}]}],
    [{'date': '2026-10-27', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-26', 'items': [{'name': '公园'}]}],
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-28', 'items': [{'name': '公园'}]}],
    [{'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
     {'date': '2026-10-27', 'items': []}],
])
async def test_missing_duplicate_wrong_or_empty_required_dates_stay_rejected(monkeypatch, days):
    _map(monkeypatch)
    monkeypatch.setattr(graph, 'gather_knowledge', AsyncMock(return_value=KnowledgeBundle(
        {'2026-10-26': [], '2026-10-27': []})))
    complete = AsyncMock(return_value=_candidate(days))
    chat = AsyncMock(return_value=_response(_candidate(days)))
    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    with pytest.raises(graph.ItineraryPlanError):
        await graph.plan_itinerary(_trip(27))
    assert complete.await_count == 0
    assert chat.await_count == 2


async def test_map_tool_exception_fallback_completes_pending_tool_messages(monkeypatch):
    session = SimpleNamespace(list_tools=AsyncMock(return_value=schemas()),
                              execute_tool=AsyncMock(side_effect=TimeoutError('map tool')))
    _map(monkeypatch, session)
    supplied = []
    calls = [_tool(), SimpleNamespace(id='map-2', function=SimpleNamespace(
        name='maps_text_search', arguments='{"keywords":"公园"}'))]

    async def chat(messages, *, tools=None, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        if len(supplied) == 1:
            return _response(tools=calls)
        pending = {call['id'] for message in messages if message['role'] == 'assistant'
                   for call in message.get('tool_calls', [])}
        completed = {message['tool_call_id'] for message in messages if message['role'] == 'tool'}
        assert pending == completed
        assert '地图查询工具当前不可用' in messages[-1]['content']
        return _response(_candidate())

    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    result = await graph._generate(_state(PlanningContext(
        history=(), trip_summary=None, latest_user_text='少走路')))
    assert result['plan'] is not None
    assert len(supplied) == 2
    assert session.execute_tool.await_count == 1


@pytest.mark.parametrize('with_context', [False, True])
@pytest.mark.parametrize('needs_repair', [False, True])
@pytest.mark.parametrize('tool_results', [[''], ['', '真实查询结果'], ['真实查询结果', '']])
async def test_first_empty_tool_result_requires_uncertainty_before_final_and_repair(
        monkeypatch, with_context, needs_repair, tool_results):
    """Ordinary bridge timeouts return '', and the very next model may finish."""
    session = SimpleNamespace(list_tools=AsyncMock(return_value=schemas()),
                              execute_tool=AsyncMock(side_effect=[execution(text) for text in tool_results]))
    _map(monkeypatch, session)
    monkeypatch.setattr(graph, 'gather_knowledge', AsyncMock(return_value=KnowledgeBundle(
        {'2026-10-26': []})))
    fallback = AsyncMock()
    monkeypatch.setattr(graph, 'fallback', fallback)
    tool_calls = [SimpleNamespace(id=f'map-{index}', function=SimpleNamespace(
        name='maps_text_search', arguments='{"keywords":"海边"}'))
        for index in range(len(tool_results))]
    supplied = []

    async def chat(messages, *, tools=None, prompt_tracking=None):
        supplied.append({'messages': [dict(message) for message in messages], 'tools': tools})
        if len(supplied) == 1:
            return _response(tools=tool_calls)
        text = '\n'.join(str(message.get('content', '')) for message in messages)
        assert all(term in text for term in (
            '不得编造', '已核验', '餐厅', '线路耗时', '船班', '日落时刻',
            '专项设施营业时间', '估计', '待确认'))
        returned_tools = [message for message in messages if message['role'] == 'tool']
        assert [message['tool_call_id'] for message in returned_tools] == [
            call.id for call in tool_calls]
        assert [message['content'] for message in returned_tools] == tool_results
        if needs_repair and len(supplied) == 2:
            return _response(_candidate([
                {'date': '2026-10-26', 'items': [{'name': '海边散步'}]},
                {'date': '2026-10-27', 'items': []}]))
        return _response(_candidate())

    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext(history=(), trip_summary=None,
                              latest_user_text='带老人游厦门，少走路') if with_context else None
    result, _ = await graph.plan_itinerary(_trip(), context)
    assert len(result.days) == 1
    assert len(supplied) == (3 if needs_repair else 2)
    assert {t['function']['name'] for t in supplied[1]['tools']} == {'maps_text_search', 'maps_around_search', 'maps_search_detail', 'maps_geo', 'maps_weather', 'maps_direction_driving', 'maps_direction_walking', 'maps_bicycling', 'maps_direction_transit_integrated'}  # A single empty result does not disable useful tools.
    if needs_repair:
        assert supplied[-1]['tools'] is None
        assert '实际输出了 2 天' in str(supplied[-1]['messages'])
        assert '完整日期列表：2026-10-26' in str(supplied[-1]['messages'])
    assert session.list_tools.await_count == 1
    assert session.execute_tool.await_count == len(tool_results)
    assert fallback.await_count == 0


async def test_date_instructions_do_not_turn_accessibility_information_into_requirement(monkeypatch):
    _map(monkeypatch)
    monkeypatch.setattr(graph.client, 'llm_chat', AsyncMock(return_value=_response(_candidate())))
    gather = AsyncMock(return_value=KnowledgeBundle({}))
    monkeypatch.setattr(graph, 'gather_knowledge', gather)
    checked = []
    from src.infrastructure.llm.knowledge import KnowledgeIssue, hard_accessibility

    def validate(plan, bundle, query):
        checked.append(query)
        return [KnowledgeIssue('test.hard_accessibility', '误判硬性无障碍')] if hard_accessibility(query) else []

    monkeypatch.setattr(graph, 'validate_knowledge_issues', validate)
    context = PlanningContext(history=(), trip_summary=None, latest_user_text='无障碍信息未知就注明')
    await graph.plan_itinerary(_trip(), context)
    assert checked == ['无障碍信息未知就注明']
    assert '2026-10-26' in gather.call_args.args[1]
