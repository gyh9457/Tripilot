"""Offline supplier boundary contracts for evidence-aware bounded repair."""

import json
from contextlib import asynccontextmanager
from datetime import date, time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
from src.domain.services.itinerary_revision import resolve_revision, snapshot_trip
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.domain.value_objects.planning_context import ContextMessage, PlanningContext
from src.domain.value_objects.time_slot import TimeSlot
from src.infrastructure.llm import graph, revision_planner
from src.infrastructure.llm.knowledge import KnowledgeBundle


def response(raw):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=raw, tool_calls=[]))])


def trip():
    return Trip(uuid4(), Destination('厦门', '中国'),
                DateRange(date(2026, 10, 27), date(2026, 10, 27)))


def row():
    return {'citation_id': 'current-garden-p1', 'attraction_id': 'xiamen_botanical_garden',
            'facts': {'opening_time': '06:30', 'closing_time': '17:30'},
            'excerpt': '园区开放时间', 'url': 'https://www.xiamenbg.cn/',
            'publisher': '厦门市园林植物园'}


def item(**changes):
    return {'name': '厦门园林植物园', 'start_time': '09:00', 'end_time': '11:00',
            'citation_ids': ['current-garden-p1'], **changes}


def raw_plan(candidate):
    return json.dumps({'days': [{'date': '2026-10-27', 'items': [candidate]}]}, ensure_ascii=False)


@asynccontextmanager
async def no_map():
    yield None


def options(messages):
    """A deterministic supplier consumes the explicit current evidence contract."""
    for message in reversed(messages):
        if '本轮引用目标索引 JSON：' in message['content']:
            return json.loads(message['content'].split('本轮引用目标索引 JSON：', 1)[1])
    return {}


@pytest.mark.parametrize('with_context', [False, True])
async def test_full_repair_receives_actual_rejected_assistant_and_original_context(monkeypatch, with_context):
    rejected = raw_plan(item(name='厦门园林植物园（西门入园）'))
    supplied = []
    evidence = KnowledgeBundle({'2026-10-27': [row()]})
    gather = AsyncMock(return_value=evidence)
    monkeypatch.setattr(graph, 'gather_knowledge', gather)
    monkeypatch.setattr(graph.amap_bridge, 'open_session', no_map)

    async def complete(system, prompt):
        return rejected

    async def chat(messages, *, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        if len(supplied) == 1:
            return response(rejected)
        assert any(message['role'] == 'assistant' and message['content'] == rejected for message in messages)
        return response(raw_plan(item()))

    monkeypatch.setattr(graph.client, 'llm_complete', complete)
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    context = PlanningContext((ContextMessage('user', '带老人，少走路'),), '上午去植物园', None) if with_context else None
    result, _ = await graph.plan_itinerary(trip(), context)
    assert result.days[0].items[0].knowledge_evidence[0]['citation_id'] == 'current-garden-p1'
    repair = supplied[-1]
    assert any('2026-10-27' in message['content'] and '园区开放时间' in message['content'] for message in repair)
    if with_context:
        assert any(message['content'] == '带老人，少走路' for message in repair)
    assert gather.await_count == 1


@pytest.mark.parametrize('bad_item', [
    item(name='厦门园林植物园（西门入园）'),
    item(citation_ids=[]),
    item(citation_ids=['saved-garden:bge-m3-v1']),
    item(type='restaurant', name='午餐与植物园游览', description='用餐后参观植物园'),
])
async def test_current_target_guidance_enables_repair_without_relaxing_validation(monkeypatch, bad_item):
    supplied = []
    monkeypatch.setattr(graph, 'gather_knowledge', AsyncMock(return_value=KnowledgeBundle({'2026-10-27': [row()]})))
    monkeypatch.setattr(graph.amap_bridge, 'open_session', no_map)

    async def chat(messages, *, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        if len(supplied) == 1:
            return response(raw_plan(bad_item))
        current = options(messages).get('2026-10-27', [])
        assert {'citation_id': 'current-garden-p1', 'target_name': '厦门园林植物园', 'purpose': 'visit_rules'} in current
        assert not any(value['citation_id'] == 'saved-garden:bge-m3-v1' for value in current)
        return response(json.dumps({'days': [{'date': '2026-10-27', 'items': [item(), {
            'type': 'restaurant', 'name': '餐厅', 'description': '午餐休息',
            'start_time': '12:00', 'end_time': '13:00', 'citation_ids': []}]}]}, ensure_ascii=False))

    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    result, _ = await graph.plan_itinerary(trip(), PlanningContext((), '上午去植物园', None))
    assert len(supplied) == 2
    assert result.days[0].items[0].knowledge_evidence[0]['citation_target'] == '厦门园林植物园'
    assert result.days[0].items[1].knowledge_evidence == []


async def test_partial_repair_uses_current_citations_and_preserves_saved_protected_evidence(monkeypatch):
    saved = trip()
    saved.status = TripStatus.GENERATED
    old = {**row(), 'citation_id': 'saved-garden:bge-m3-v1'}
    saved.days = [Day(day_number=1, date=date(2026, 10, 27), items=[
        TripItem(name='公园', time_slot=TimeSlot(time(9), time(11)), knowledge_evidence=[old]),
        TripItem(type='hotel', name='酒店', order=1, knowledge_evidence=[old])])]
    before = snapshot_trip(saved)
    scope = resolve_revision(saved, '第一天上午换成植物园').scope
    assert scope is not None
    rejected = json.dumps({'items': [item(name='厦门园林植物园（上午游园）', citation_ids=[old['citation_id']])]}, ensure_ascii=False)
    supplied = []
    gather = AsyncMock(return_value=KnowledgeBundle({'2026-10-27': [row()]}))
    monkeypatch.setattr(revision_planner, 'gather_knowledge', gather)
    monkeypatch.setattr(revision_planner.amap_bridge, 'open_session', no_map)

    async def chat(messages, *, prompt_tracking=None):
        supplied.append([dict(message) for message in messages])
        if len(supplied) == 1:
            return response(rejected)
        assert any(message['role'] == 'assistant' and message['content'] == rejected for message in messages)
        # Repair must foreground the current dated contract, after the rejected candidate.
        current = options([messages[-1]])
        assert {'citation_id': 'current-garden-p1', 'target_name': '厦门园林植物园', 'purpose': 'visit_rules'} in current.get('2026-10-27', [])
        assert 'saved-garden:bge-m3-v1' in str(messages[:-2])
        return response(json.dumps({'items': [item(replaces_item_id=str(saved.days[0].items[0].id))]}, ensure_ascii=False))

    monkeypatch.setattr(revision_planner.client, 'llm_chat', chat)
    result = await revision_planner.generate_revision(saved, {'scope': scope.to_dict()})
    assert len(supplied) == 2 and gather.await_count == 1
    assert snapshot_trip(saved) == before
    assert result.trip.days[0].items[1] == saved.days[0].items[1]
    assert result.trip.days[0].items[0].knowledge_evidence[0]['citation_id'] == 'current-garden-p1'
