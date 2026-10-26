from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domain.interfaces.planning_operations import PlanningOperation


@pytest.mark.asyncio
async def test_completed_parse_replay_does_not_call_extractor_or_dispatch():
    from src.application.operation_codec import encode
    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    operation_id, user_id = uuid4(), uuid4()
    parsed = ParsedRequirement(None, None, TravelPreferences(), intent="off_topic")
    operations = AsyncMock()
    operations.reserve.return_value = PlanningOperation(operation_id, "succeeded", response={"parsed": encode(parsed)}, response_status=200)
    extractor = AsyncMock()
    result = await PlanningOperationUseCases(operations, AsyncMock(), extractor, AsyncMock()).parse(user_id, operation_id, "hello")
    assert result.intent == "off_topic"
    extractor.parse.assert_not_awaited()


@pytest.mark.asyncio
async def test_unsupported_hard_condition_clarifies_without_staging_generation():
    from datetime import date

    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.entities.conversation import Message, MessageRole
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.planning_context import PlanningContext
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement

    operations, reads, extractor, queue, knowledge = (AsyncMock() for _ in range(5))
    parsed = ParsedRequirement(Destination('厦门', '中国'), DateRange(date(2026,10,26), date(2026,10,26)),
                               TravelPreferences(), constraints=['必须全程轮椅可通行'], action='confirm')
    extractor.parse.return_value = parsed
    knowledge.preflight.return_value = '缺少通行依据，是否接受待确认方案？'
    service = PlanningOperationUseCases(operations, reads, extractor, queue, knowledge_explainer=knowledge)
    cid, uid, mid = uuid4(), uuid4(), uuid4()
    user = Message(id=mid, conversation_id=cid, role=MessageRole.USER, content='生成')
    result, _, generate, staged_trip, _ = await service._ordinary_turn(
        None, '生成', [], cid, uid, mid, user, PlanningContext((), '生成', None))
    assert not generate
    assert staged_trip is None
    assert '是否接受' in result.assistant_message.content
    assert operations.complete_response.call_args.kwargs['trip'] is None
    queue.enqueue_trip_generation.assert_not_awaited()


@pytest.mark.asyncio
async def test_partial_turn_saves_effective_history_constraints_for_retries():
    from datetime import date, time

    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.entities.conversation import Message, MessageRole
    from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.domain.value_objects.time_slot import TimeSlot

    cid, uid, mid = uuid4(), uuid4(), uuid4()
    saved = Trip(uid, Destination('厦门', '中国'), DateRange(date(2026, 10, 26), date(2026, 10, 26)),
                 conversation_id=cid)
    saved.status, saved.current_version_id = TripStatus.GENERATED, uuid4()
    saved.days = [Day(day_number=1, date=date(2026, 10, 26), items=[
        TripItem(name='公园', time_slot=TimeSlot(time(10), time(11)))])]
    history = [Message(id=uuid4(), conversation_id=cid, role=MessageRole.USER, content='必须全程轮椅可通行')]
    extractor = AsyncMock()
    extractor.parse.return_value = ParsedRequirement(saved.destination, saved.date_range, TravelPreferences(),
                                                     constraints=['必须全程轮椅可通行'])
    operations = AsyncMock()
    service = PlanningOperationUseCases(operations, AsyncMock(), extractor, AsyncMock(), knowledge_explainer=AsyncMock())
    instruction = '第一天上午换成植物园'
    user = Message(id=mid, conversation_id=cid, role=MessageRole.USER, content=instruction)
    result, _ = await service._revision_turn(saved, instruction, history, cid, uid, mid, user)
    assert result.revision['knowledge_constraints'] == ['必须全程轮椅可通行']
    assert extractor.parse.call_args.kwargs['context'].history[0].content == '必须全程轮椅可通行'
    assert operations.complete_response.call_args.kwargs['revision']['knowledge_constraints'] == ['必须全程轮椅可通行']


@pytest.mark.asyncio
async def test_real_monday_mandatory_museum_preflight_blocks_generation(monkeypatch):
    """The API ordinary-turn boundary must clarify before any planner dispatch."""
    from datetime import date

    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.entities.conversation import Message, MessageRole
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.planning_context import PlanningContext
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.infrastructure.llm import knowledge

    operations, extractor, queue = AsyncMock(), AsyncMock(), AsyncMock()
    parsed = ParsedRequirement(Destination('厦门', '中国'),
        DateRange(date(2026, 10, 26), date(2026, 10, 26)), TravelPreferences(),
        must_visit=['厦门市博物馆主馆'], action='confirm')
    extractor.parse.return_value = parsed
    retriever = AsyncMock()
    retriever.retrieve.return_value = [{
        'citation_id': 'current-museum-p1', 'attraction_id': 'xiamen_museum_main',
        'facts': {'closed_weekdays': [0]}, 'url': 'https://www.xmmuseum.com/'}]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    service = PlanningOperationUseCases(operations, AsyncMock(), extractor, queue,
                                        knowledge_explainer=knowledge.KnowledgeExplainer())
    cid, uid, mid = uuid4(), uuid4(), uuid4()
    text = '周一必须去厦门市博物馆主馆'
    user = Message(id=mid, conversation_id=cid, role=MessageRole.USER, content=text)
    result, _, generate, staged_trip, context = await service._ordinary_turn(
        None, text, [], cid, uid, mid, user, PlanningContext((), text, None))
    assert not generate and staged_trip is None
    assert context.requirement.must_visit == ['厦门市博物馆主馆']
    assert all(word in result.assistant_message.content for word in (
        '厦门市博物馆主馆', '2026-10-26', '闭馆', '更改日期', '更换景点', 'current-museum-p1'))
    assert extractor.parse.await_count == retriever.retrieve.await_count == 1
    assert operations.complete_response.call_args.kwargs['trip'] is None
    queue.enqueue_trip_generation.assert_not_awaited()


@pytest.fixture
def explanation_submit_service():
    from datetime import date, time

    from src.application.use_cases.planning_operation_use_cases import PlanningOperationUseCases
    from src.domain.entities.conversation import Conversation
    from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.domain.value_objects.time_slot import TimeSlot
    from src.infrastructure.llm.knowledge import KnowledgeExplainer

    uid, cid, mid = uuid4(), uuid4(), uuid4()
    trip = Trip(uid, Destination('厦门', '中国'), DateRange(date(2026, 10, 27), date(2026, 10, 28)),
                conversation_id=cid, status=TripStatus.GENERATED, current_version_id=uuid4())
    row = {'citation_id': 'saved-garden-p1', 'attraction_id': 'xiamen_botanical_garden',
           'title': '原规划资料', 'publisher': '园林植物园', 'version': 'saved-v1',
           'excerpt': '原规划参观条件', 'url': 'https://www.xiamenbg.cn/'}
    trip.days = [Day(day_number=1, date=date(2026, 10, 27), items=[TripItem(
        name='厦门园林植物园', time_slot=TimeSlot(time(9), time(11)), knowledge_evidence=[row],
        knowledge_unknowns=['当日预约余量待确认'])]),
        Day(day_number=2, date=date(2026, 10, 28), items=[TripItem(
            name='海边散步', time_slot=TimeSlot(time(9), time(11)))])]
    operations, reads, extractor, queue = (AsyncMock() for _ in range(4))
    operations.reserve.return_value = PlanningOperation(mid, 'reserved')
    operations.complete_response.return_value = PlanningOperation(mid, 'succeeded')
    operations.cancellation_requested.return_value = False
    operations.get.return_value = PlanningOperation(mid, 'queued')
    reads.context.return_value = ((Conversation(uid, id=cid), [], trip.id), trip)
    extractor.parse.return_value = ParsedRequirement(trip.destination, trip.date_range, trip.preferences, action='revise')
    service = PlanningOperationUseCases(operations, reads, extractor, queue, knowledge_explainer=KnowledgeExplainer())
    return service, trip, operations, extractor, queue, row, (cid, uid, mid)


@pytest.mark.parametrize('current', [False, True])
async def test_submit_routes_explicit_read_only_evidence_inquiry_to_real_explainer(monkeypatch, explanation_submit_service, current):
    from copy import deepcopy
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from src.infrastructure.llm import knowledge

    service, trip, operations, extractor, queue, saved_row, ids = explanation_submit_service
    before = deepcopy(trip)
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
    latest = {**saved_row, 'citation_id': 'current-garden-p1', 'title': '当前资料', 'version': 'current-v2'}
    gather = AsyncMock(return_value=knowledge.KnowledgeBundle({today: [latest]}))
    monkeypatch.setattr(knowledge, 'gather_knowledge', gather)
    text = ('当前最新预约规则是什么？请与原规划保存依据区分，不修改行程。' if current else
            '当时为什么这样安排？请说明原规划保存的依据，不修改行程。')
    result = await service.submit(*ids, text)
    assert result.parsed.intent == 'inquiry' and result.revision is None
    assert ('与原规划版本依据分开' if current else '原规划版本保存') in result.assistant_message.content
    assert ('current-garden-p1' if current else 'saved-garden-p1') in result.assistant_message.content
    assert 'https://' in result.assistant_message.content
    assert trip == before and result.trip == before
    assert operations.complete_response.call_args.kwargs['trip'] is None
    extractor.parse.assert_not_awaited()
    queue.enqueue_trip_generation.assert_not_awaited()
    assert gather.await_count == int(current)


@pytest.mark.parametrize('text', [
    '请说明原规划依据，不修改行程。但修改第一天上午。',
    '修改第一天上午。请说明原规划依据，不修改行程。',
    '说明原规划依据，并修改第一天上午。',
    '请说明原规划依据，并非不修改行程。',
    '预约规则，不修改行程。',
    '请说明原规划依据，不修改行程里的酒店。',
])
async def test_submit_keeps_mixed_or_ambiguous_edits_on_conservative_revision_path(explanation_submit_service, text):
    from copy import deepcopy

    service, trip, operations, extractor, queue, _, ids = explanation_submit_service
    before = deepcopy(trip)
    result = await service.submit(*ids, text)
    assert result.revision['state'] == 'clarification'
    assert result.parsed.intent == 'planning'
    assert '原规划版本保存' not in result.assistant_message.content
    assert trip == before and operations.complete_response.call_args.kwargs['trip'] is None
    queue.enqueue_trip_generation.assert_not_awaited()
    extractor.parse.assert_not_awaited()


async def test_submit_preserves_supported_positive_edit_dispatch(explanation_submit_service):
    service, trip, _, extractor, queue, _, ids = explanation_submit_service
    result = await service.submit(*ids, '只修改第一天上午，改成稍晚开始的安排。')
    assert result.revision['mode'] == 'partial' and result.revision['state'] == 'accepted'
    assert result.revision['baseline_version_id'] == str(trip.current_version_id)
    assert extractor.parse.await_count == queue.enqueue_trip_generation.await_count == 1
