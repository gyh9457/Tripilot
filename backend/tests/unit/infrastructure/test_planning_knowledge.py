from datetime import date
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from src.domain.entities.trip import Trip
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.llm.schemas import TripPlan


def trip():
    return Trip(uuid4(), Destination('厦门', '中国'), DateRange(date(2026, 10, 26), date(2026, 10, 26)))


def evidence():
    return {'citation_id': 'museum-v1-p1', 'attraction_id': 'xiamen_museum_main',
            'title': '参观指南', 'publisher': '厦门市博物馆', 'url': 'https://www.xmmuseum.com/',
            'version': 'v1', 'paragraph_id': 'p1', 'excerpt': '周一闭馆',
            'facts': {'closed_weekdays': [0]}, 'retrieval_mode': 'hybrid'}


def plan(**changes):
    item = {'name': '厦门市博物馆主馆', 'start_time': '10:00', 'end_time': '11:00', **changes}
    return TripPlan.model_validate({'days': [{'date': '2026-10-26', 'items': [item]}]})


@pytest.mark.asyncio
async def test_xiamen_planning_actively_retrieves_rules(monkeypatch):
    from src.infrastructure.llm import knowledge
    retriever = AsyncMock()
    retriever.retrieve.return_value = [evidence()]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    bundle = await knowledge.gather_knowledge(trip(), '带老人参观博物馆')
    assert retriever.retrieve.await_count == 4
    assert 'museum-v1-p1' in bundle.prompt
    assert '周一闭馆' in bundle.prompt


def test_closure_changes_validation_not_just_citation():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    result = plan(citation_ids=['museum-v1-p1'])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}), '普通游览')
    assert any('闭馆' in error for error in errors)


def test_invalid_or_cross_place_citation_rejected():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    result = plan(name='胡里山炮台', citation_ids=['museum-v1-p1'])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}), '')
    assert any('引用' in error for error in errors)


def test_actual_evidence_attached_and_unknown_accessibility_explicit():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    item = evidence(); item['facts'] = {}
    result = plan(citation_ids=['museum-v1-p1'])
    assert not validate_knowledge(result, KnowledgeBundle({'2026-10-26': [item]}), '尽量少走路')
    assert result.days[0].items[0].knowledge_evidence[0]['excerpt'] == '周一闭馆'
    assert result.days[0].items[0].knowledge_unknowns


def test_hard_wheelchair_requirement_rejects_unproven_route():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    result = plan(name='任意公园')
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': []}), '必须全程轮椅可通行')
    assert any('轮椅' in error for error in errors)


@pytest.mark.asyncio
async def test_graph_includes_rules_in_supplier_context_and_refuses_closed_day(monkeypatch):
    import json
    from contextlib import asynccontextmanager

    from src.infrastructure.llm import graph, knowledge
    retriever = AsyncMock()
    retriever.retrieve.return_value = [evidence()]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    supplied = []

    async def completion(system, prompt):
        supplied.append(system + prompt)
        return json.dumps({'days': [{'date': '2026-10-26', 'items': [{
            'name': '厦门市博物馆主馆', 'start_time': '10:00', 'end_time': '11:00',
            'citation_ids': ['museum-v1-p1']}]}]})

    @asynccontextmanager
    async def no_map():
        yield None

    monkeypatch.setattr(graph.amap_bridge, 'open_session', no_map)
    monkeypatch.setattr(graph.client, 'llm_complete', completion)
    from litellm import ModelResponse
    async def chat(messages, *, prompt_tracking=None):
        supplied.append(str(messages))
        return ModelResponse(choices=[{'message': {'role': 'assistant', 'content': await completion('', '')}}])
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    with pytest.raises(graph.ItineraryPlanError, match='闭馆'):
        await graph.plan_itinerary(trip())
    assert '周一闭馆' in supplied[0]


@pytest.mark.asyncio
async def test_partial_revision_closure_preserves_original(monkeypatch):
    import json
    from contextlib import asynccontextmanager
    from datetime import time

    from litellm import ModelResponse

    from src.domain.entities.trip import Day, TripItem, TripStatus
    from src.domain.services.itinerary_revision import RevisionValidationError, resolve_revision
    from src.domain.value_objects.time_slot import TimeSlot
    from src.infrastructure.llm import knowledge, revision_planner
    original = trip()
    original.status = TripStatus.GENERATED
    original.days = [Day(day_number=1, date=date(2026,10,26), items=[TripItem(name='公园', time_slot=TimeSlot(time(10),time(11)))])]
    scope = resolve_revision(original, '第一天上午换成博物馆').scope
    retriever = AsyncMock()
    retriever.retrieve.return_value = [evidence()]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    payload = {'items': [{'name':'厦门市博物馆主馆','start_time':'10:00','end_time':'11:00','citation_ids':['museum-v1-p1']}]}
    monkeypatch.setattr(revision_planner.client, 'llm_chat', AsyncMock(return_value=ModelResponse(choices=[{'message':{'role':'assistant','content':json.dumps(payload)}}])))
    @asynccontextmanager
    async def no_map():
        yield None
    monkeypatch.setattr(revision_planner.amap_bridge, 'open_session', no_map)
    with pytest.raises(RevisionValidationError):
        await revision_planner.generate_revision(original, {'scope':scope.to_dict()})
    assert original.days[0].items[0].name == '公园'
    assert retriever.retrieve.await_count > 0


@pytest.mark.asyncio
async def test_explanation_uses_saved_version_without_retrieval(monkeypatch):
    from src.domain.entities.trip import Day, TripItem
    from src.infrastructure.llm.knowledge import KnowledgeExplainer
    saved = trip()
    saved.days = [Day(items=[TripItem(name='厦门市博物馆主馆', knowledge_evidence=[evidence()])])]
    answer = await KnowledgeExplainer().explain(saved, '为什么把博物馆安排在这里？')
    assert '周一闭馆' in answer
    assert 'museum-v1-p1' in answer
    assert '原规划' in answer


def test_disabled_knowledge_cannot_publish_model_fabricated_sources():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    result = plan(knowledge_evidence=[evidence()], knowledge_unknowns=['模型编造'])
    validate_knowledge(result, KnowledgeBundle({}, enabled=False), '')
    assert result.days[0].items[0].knowledge_evidence == []
    assert result.days[0].items[0].knowledge_unknowns == []


@pytest.mark.parametrize('item_type', ['restaurant', 'rest'])
@pytest.mark.parametrize('name', ['厦门市博物馆主馆', '厦门市博物馆主馆参观'])
def test_known_place_cannot_evade_closure_by_changing_type(item_type, name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    result = plan(name=name, type=item_type, description='午餐休息', citation_ids=['museum-v1-p1'])
    assert any('闭馆' in e for e in validate_knowledge(result, KnowledgeBundle({'2026-10-26':[evidence()]}), ''))


def test_weekend_uses_weekend_hours():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closing_time':'17:30','last_entry':'17:00', 'hours_variants':[{'condition':'周末及重要节假日','closing_time':'20:00','last_entry':'19:30'}]}
    result = plan(start_time='18:00',end_time='19:00',citation_ids=['museum-v1-p1'])
    result.days[0].date = '2026-10-25'
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-25':[row]}), '') == []


def test_unresolved_calendar_exceptions_are_explicit_unknowns():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'hours_condition': '工作日，周一及除夕闭馆；重要节假日延时'}
    result = plan(citation_ids=['museum-v1-p1'])
    validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('重要节假日' in text and '核对' in text for text in result.days[0].items[0].knowledge_unknowns)


def test_explicit_lunar_closure_rejects_eve_on_a_non_monday():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closed_lunar_holidays': ['new_year_eve'], 'closed_weekdays': [0]}
    result = plan(citation_ids=['museum-v1-p1'])
    result.days[0].date = '2027-02-05'
    errors = validate_knowledge(result, KnowledgeBundle({'2027-02-05': [row]}), '')
    assert any('除夕' in text and '闭馆' in text for text in errors)


def test_lunar_new_year_itself_is_not_inferred_closed():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closed_lunar_holidays': ['new_year_eve']}
    result = plan(citation_ids=['museum-v1-p1'])
    result.days[0].date = '2027-02-06'
    assert not validate_knowledge(result, KnowledgeBundle({'2027-02-06': [row]}), '')


def test_conflicting_lunar_closure_is_unknown_not_definite_rule():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closed_lunar_holidays': ['new_year_eve'], 'conflict': True}
    result = plan(citation_ids=['museum-v1-p1'])
    result.days[0].date = '2027-02-05'
    assert not validate_knowledge(result, KnowledgeBundle({'2027-02-05': [row]}), '')
    assert any('冲突' in text for text in result.days[0].items[0].knowledge_unknowns)


def test_out_of_range_lunar_calendar_remains_explicit_unknown():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closed_lunar_holidays': ['new_year_eve']}
    result = plan(citation_ids=['museum-v1-p1'])
    result.days[0].date = '2200-02-05'
    assert not validate_knowledge(result, KnowledgeBundle({'2200-02-05': [row]}), '')
    assert any('农历' in text and '核对' in text for text in result.days[0].items[0].knowledge_unknowns)


def test_important_holiday_does_not_automatically_enable_extended_hours():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closing_time': '17:30', 'hours_variants': [
        {'condition': '重要节假日', 'closing_time': '20:00'}]}
    result = plan(start_time='18:00', end_time='19:00', citation_ids=['museum-v1-p1'])
    result.days[0].date = '2026-10-01'
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-01': [row]}), '')
    assert any('关闭时间' in text for text in errors)
    assert any('重要节假日' in text for text in result.days[0].items[0].knowledge_unknowns)


@pytest.mark.parametrize(('visit_date', 'allowed'), [('2027-05-01', True), ('2027-10-07', True),
                                                    ('2027-10-08', False), ('2027-04-30', False)])
def test_official_month_day_range_selects_seasonal_hours(visit_date, allowed):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['attraction_id'] = 'xiamen_botanical_garden'
    row['facts'] = {'opening_time': '06:30', 'closing_time': '17:30', 'hours_variants': [
        {'condition': '5月1日-10月7日', 'start_month_day': '05-01', 'end_month_day': '10-07',
         'closing_time': '18:00'}]}
    result = plan(name='厦门植物园', start_time='17:00', end_time='18:00', citation_ids=['museum-v1-p1'])
    result.days[0].date = visit_date
    errors = validate_knowledge(result, KnowledgeBundle({visit_date: [row]}), '')
    assert bool(errors) is not allowed


def test_month_day_period_can_wrap_new_year():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row['facts'] = {'closing_time': '18:00', 'hours_variants': [
        {'condition': '冬季', 'start_month_day': '10-08', 'end_month_day': '04-30', 'closing_time': '17:30'}]}
    result = plan(start_time='17:00', end_time='18:00', citation_ids=['museum-v1-p1'])
    result.days[0].date = '2027-01-03'
    assert validate_knowledge(result, KnowledgeBundle({'2027-01-03': [row]}), '')


@pytest.mark.parametrize(('visit_date', 'allowed'), [('2027-07-07', False), ('2027-12-07', False)])
def test_conflict_envelope_uses_only_seasonally_applicable_hours(visit_date, allowed):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    seasonal = evidence()
    seasonal['attraction_id'] = 'shuzhuang_garden'
    seasonal['facts'] = {'opening_time': '08:30', 'closing_time': '17:30', 'conflict': True,
                         'hours_variants': [{'start_month_day': '06-01', 'end_month_day': '09-30',
                                             'closing_time': '18:00'}]}
    notice = {**seasonal, 'citation_id': 'notice-v1-p1',
              'facts': {'opening_time': '08:30', 'closing_time': '17:30', 'conflict': True}}
    result = plan(name='菽庄花园', start_time='17:00', end_time='17:45', citation_ids=['museum-v1-p1'])
    result.days[0].date = visit_date
    errors = validate_knowledge(result, KnowledgeBundle({visit_date: [seasonal, notice]}), '')
    assert bool(errors) is not allowed
    assert any('冲突' in text for text in result.days[0].items[0].knowledge_unknowns)


@pytest.mark.asyncio
async def test_hard_requirement_preflight_asks_before_generation(monkeypatch):
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.infrastructure.llm import knowledge
    saved = trip()
    parsed = ParsedRequirement(saved.destination, saved.date_range, TravelPreferences(), constraints=['必须全程轮椅可通行'])
    retriever = AsyncMock(); retriever.retrieve.return_value = []
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    reason = await knowledge.KnowledgeExplainer().preflight(parsed, None)
    assert '确认' in reason


def test_conflicting_hours_still_reject_time_outside_all_sources():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence(); row['attraction_id']='shuzhuang_garden'
    row['facts']={'conflict':True,'opening_time':'08:30','closing_time':'17:30'}
    result=plan(name='菽庄花园',start_time='02:00',end_time='03:00',citation_ids=['museum-v1-p1'])
    assert any('开放时间' in e for e in validate_knowledge(result,KnowledgeBundle({'2026-10-26':[row]}),''))


@pytest.mark.asyncio
async def test_revision_retry_retains_saved_hard_constraints(monkeypatch):
    import json
    from contextlib import asynccontextmanager
    from datetime import time

    from litellm import ModelResponse

    from src.domain.entities.trip import Day, TripItem, TripStatus
    from src.domain.services.itinerary_revision import RevisionValidationError, resolve_revision
    from src.domain.value_objects.time_slot import TimeSlot
    from src.infrastructure.llm import knowledge, revision_planner

    original = trip()
    original.status = TripStatus.GENERATED
    original.days = [Day(day_number=1, date=date(2026, 10, 26), items=[
        TripItem(name='公园', time_slot=TimeSlot(time(10), time(11)))])]
    scope = resolve_revision(original, '第一天上午换成植物园').scope
    assert scope is not None
    row = evidence()
    row.update(attraction_id='xiamen_botanical_garden', facts={})
    retriever = AsyncMock()
    retriever.retrieve.return_value = [row]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)

    @asynccontextmanager
    async def no_map():
        yield None

    monkeypatch.setattr(revision_planner.amap_bridge, 'open_session', no_map)
    raw = json.dumps({'items': [{'name': '厦门植物园', 'start_time': '10:00', 'end_time': '11:00',
                                'citation_ids': ['museum-v1-p1']}]})
    monkeypatch.setattr(revision_planner.client, 'llm_chat', AsyncMock(return_value=ModelResponse(
        choices=[{'message': {'role': 'assistant', 'content': raw}}])))
    with pytest.raises(RevisionValidationError):
        await revision_planner.generate_revision(original, {
            'scope': scope.to_dict(), 'knowledge_constraints': ['必须全程轮椅可通行']})
    assert '必须全程轮椅可通行' in retriever.retrieve.call_args.args[2]


def test_historical_introduction_does_not_establish_current_visit_rules():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge
    row = evidence()
    row.update(attraction_id='hulishan_fort', facts={})
    result = plan(name='胡里山炮台', citation_ids=['museum-v1-p1'])
    assert not validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    unknowns = '、'.join(result.days[0].items[0].knowledge_unknowns)
    assert '现行开放' in unknowns and '预约规则' in unknowns


@pytest.mark.asyncio
@pytest.mark.parametrize(('dates', 'conflict', 'clarifies'), [
    (('2027-02-05', '2027-02-05'), False, True),
    (('2027-02-05', '2027-02-06'), False, False),
    (('2027-02-05', '2027-02-05'), True, False),
])
async def test_must_visit_closure_preflight_preserves_user_choice(monkeypatch, dates, conflict, clarifies):
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.infrastructure.llm import knowledge
    row = evidence()
    row['facts'] = {'closed_lunar_holidays': ['new_year_eve'], 'conflict': conflict}
    retriever = AsyncMock()
    retriever.retrieve.return_value = [row]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    parsed = ParsedRequirement(Destination('厦门', '中国'), DateRange(*map(date.fromisoformat, dates)),
                               TravelPreferences(), must_visit=['厦门市博物馆主馆'])
    answer = await knowledge.KnowledgeExplainer().preflight(parsed, None)
    assert bool(answer) is clarifies
    if clarifies:
        assert all(text in answer for text in ('除夕', '闭馆', '更换', '日期', row['citation_id'], row['url']))


def source_evidence(source_id):
    import json
    from pathlib import Path

    source = json.loads((Path(__file__).resolve().parents[3] / 'knowledge' / 'xiamen' /
                         'sources' / f'{source_id}.json').read_text())
    return {**evidence(), 'citation_id': f'{source_id}-p1', 'source_id': source_id,
            'attraction_id': source['place_id'], 'url': source['url'],
            'publisher': source['publisher'], 'excerpt': source['text'], 'facts': source['facts']}


@pytest.mark.parametrize('name', [
    '厦门市博物馆未审核分馆', '厦门市博物馆主馆新馆', '未来厦门市博物馆',
    '厦门博物馆分馆参观', '厦门市博物馆（未审核分馆）',
])
def test_unreviewed_names_cannot_borrow_archived_main_museum_rules(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('museum-main-hours')
    result = plan(name=name, type='activity', citation_ids=[row['citation_id']])
    result.days[0].date = '2026-10-27'
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-27': [row]}), '')
    assert any('引用' in error for error in errors)
    assert result.days[0].items[0].knowledge_evidence == []
    assert any('未提供' in text for text in result.days[0].items[0].knowledge_unknowns)


@pytest.mark.parametrize('name', [
    '厦门市博物馆主馆', '厦门市博物馆', '厦门博物馆',
    '厦门市博物馆主馆参观', '厦门市博物馆游览', ' 厦门博物馆 ',
])
def test_reviewed_museum_names_and_bounded_visit_suffix_keep_archived_rules(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('museum-main-hours')
    result = plan(name=name, citation_ids=[row['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('闭馆' in error for error in errors)
    assert not any('引用' in error for error in errors)
    assert result.days[0].items[0].knowledge_evidence[0]['citation_purpose'] == 'visit_rules'


@pytest.mark.parametrize('name', ['厦门革命烈士事迹陈列馆', '厦门园林植物园',
                                 '深田图强文史展厅', '政治生活馆', '中华儿女美术馆', '胡里山炮台'])
def test_named_historical_route_members_keep_purpose_without_inheriting_host_rules(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    # Even stored host conditions cannot become current rules for a route mention.
    row['facts'] = {**row['facts'], 'closed_weekdays': [0], 'opening_time': '12:00',
                    'reservation_required': True, 'full_route_wheelchair_accessible': True}
    result = plan(name=name, citation_ids=[row['citation_id']])
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '') == []
    item = result.days[0].items[0]
    assert item.knowledge_evidence[0]['citation_purpose'] == 'historical_route'
    assert item.knowledge_evidence[0]['citation_target'] == name
    unknowns = '、'.join(item.knowledge_unknowns)
    assert all(text in unknowns for text in ('历史', '现行开放', '预约规则', '轮椅'))
    assert '需提前预约；' not in unknowns
    assert any('轮椅' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), '必须全程轮椅可通行'))


def test_beach_can_cite_only_geography_without_garden_hours_or_sunset():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name='港仔后沙滩', start_time='18:00', end_time='19:00',
                  citation_ids=[row['citation_id']])
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '') == []
    item = result.days[0].items[0]
    assert item.knowledge_evidence[0]['citation_purpose'] == 'geographic_relation'
    unknowns = '、'.join(item.knowledge_unknowns)
    assert all(text in unknowns for text in ('地理关系', '现行开放', '日落', '预约规则'))


@pytest.mark.parametrize(('name', 'source_id'), [
    ('任意新景点', 'hulishan-study-route'), ('厦门市博物馆主馆', 'hulishan-study-route'),
    ('厦门市博物馆郑成功纪念馆', 'hulishan-study-route'),
    ('厦门市博物馆纪念馆', 'museum-main-hours'), ('鼓浪屿', 'shuzhuang-guide'),
])
def test_unlisted_places_and_fake_museum_branches_cannot_claim_a_source(name, source_id):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence(source_id)
    result = plan(name=name, citation_ids=[row['citation_id']])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.parametrize('mutation', ['no_metadata', 'forged_target', 'unknown_id', 'wrong_source'])
def test_model_cannot_authorize_cross_place_citations(mutation):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    target = '港仔后沙滩'
    if mutation == 'no_metadata':
        row['facts'] = {}
    elif mutation == 'forged_target':
        target = '任意新景点'
        row['facts'] = {'citation_scopes': [{'target_name': target, 'purpose': 'geographic_relation'}]}
    elif mutation == 'wrong_source':
        row['source_id'] = 'unreviewed-source'
    citation = 'nonexistent-id' if mutation == 'unknown_id' else row['citation_id']
    result = plan(name=target, citation_ids=[citation])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.parametrize(('name', 'item_type'), [('菽庄花园附近午餐', 'restaurant'),
                                               ('厦门市博物馆主馆附近午餐', 'restaurant'),
                                               ('厦门市博物馆附近休息', 'rest')])
@pytest.mark.parametrize('query', ['', '必须全程轮椅可通行'])
def test_explicit_meal_or_rest_near_attraction_needs_no_visit_citation(name, item_type, query):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    rows = [source_evidence('shuzhuang-guide'), source_evidence('museum-main-hours')]
    result = plan(name=name, type=item_type)
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-26': rows}), query) == []
    assert result.days[0].items[0].knowledge_evidence == []
    # A meal/rest name does not grant authority to cite attraction admission rules.
    result.days[0].items[0].citation_ids = [rows[0]['citation_id']]
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': rows}), query))


def test_restaurant_type_cannot_hide_an_explicit_museum_visit():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    result = plan(name='厦门市博物馆主馆附近午餐', type='restaurant', description='随后参观主馆',
                  citation_ids=['museum-v1-p1'])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [evidence()]}), ''))
    assert result.days[0].items[0].knowledge_evidence == []


@pytest.mark.parametrize('query', ['', '必须全程轮椅可通行'])
def test_uncited_mixed_meal_and_visit_requires_an_explicit_separate_visit_target(query):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('museum-main-hours')
    result = plan(name='厦门市博物馆主馆附近午餐', type='restaurant', description='随后参观主馆',
                  citation_ids=[])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), query)
    assert any('拆分' in error and '参观' in error for error in errors)
    assert not any('闭馆' in error for error in errors)
    item = result.days[0].items[0]
    assert item.knowledge_evidence == []
    assert any('参观条件' in unknown for unknown in item.knowledge_unknowns)
    assert any('全程轮椅' in error for error in errors) is bool(query)


def test_legacy_own_place_evidence_retains_admission_validation_and_gets_purpose():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    result = plan(citation_ids=['museum-v1-p1'])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}), '')
    assert any('闭馆' in error for error in errors)
    assert result.days[0].items[0].knowledge_evidence[0]['citation_purpose'] == 'visit_rules'


@pytest.mark.parametrize('purpose', ['', 'unknown', 'visit_rules'])
def test_unapproved_scope_purpose_cannot_authorize_cross_object_reference(purpose):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    row['facts'] = {'citation_scopes': [{'target_name': '港仔后沙滩', 'purpose': purpose}]}
    result = plan(name='港仔后沙滩', citation_ids=[row['citation_id']])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.parametrize(('name', 'allowed'), [
    ('厦门革命烈士事迹陈列馆、中华儿女美术馆', True),
    ('厦门革命烈士事迹陈列馆、任意新景点', False),
    ('厦门市博物馆主馆、任意新景点', False),
])
def test_combined_item_requires_every_named_object_to_be_authorized(name, allowed):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('museum-main-hours' if '主馆' in name else 'hulishan-study-route')
    result = plan(name=name, citation_ids=[row['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('引用' in error for error in errors) is not allowed


def test_historical_citation_cannot_replace_available_current_visit_evidence():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    historical = source_evidence('hulishan-study-route')
    current = source_evidence('botanical-ticket-guide')
    result = plan(name='厦门园林植物园', citation_ids=[historical['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [historical, current]}), '')
    assert any('缺少实际参观依据引用' in error for error in errors)


def test_restricted_evidence_does_not_export_host_admission_facts_as_target_facts():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    row['facts'] = {**row['facts'], 'opening_time': '12:00', 'reservation_required': True,
                    'closed_weekdays': [0], 'full_route_wheelchair_accessible': True}
    result = plan(name='中华儿女美术馆', citation_ids=[row['citation_id']])
    validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    saved = result.days[0].items[0].knowledge_evidence[0]
    assert all(key not in saved['facts'] for key in (
        'opening_time', 'reservation_required', 'closed_weekdays', 'full_route_wheelchair_accessible'))
    # Bundle facts remain available to the source owner; validation never mutates retrieval rows.
    assert row['facts']['reservation_required'] is True


def test_truncated_metadata_cannot_turn_a_historical_owner_into_current_rules():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    row['facts'] = {**row['facts'], 'citation_scopes': row['facts']['citation_scopes'][:1],
                    'opening_time': '12:00', 'reservation_required': True}
    result = plan(name='胡里山炮台', citation_ids=[row['citation_id']])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.parametrize('name', ['菽庄花园钢琴博物馆', '菽庄花园钢琴一馆', '菽庄花园未知展馆'])
def test_subfacility_does_not_inherit_garden_hours_from_a_name_prefix(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name=name, start_time='07:00', end_time='08:00', citation_ids=[row['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('引用' in error for error in errors)
    assert not any('早于开放' in error for error in errors)
    assert result.days[0].items[0].knowledge_unknowns


def test_route_reference_cannot_evade_hard_accessibility_by_using_another_item_type():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    result = plan(name='中华儿女美术馆', type='restaurant', citation_ids=[row['citation_id']])
    assert any('轮椅' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), '必须全程轮椅可通行'))


def test_parent_garden_visit_keeps_rules_while_named_child_conditions_remain_separate():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name='菽庄花园（含鼓浪屿钢琴博物馆）', start_time='07:00', end_time='08:00',
                  citation_ids=[row['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('早于开放' in error for error in errors)
    assert not any('引用' in error for error in errors)
    item = result.days[0].items[0]
    assert item.knowledge_evidence[0]['citation_target'] == '菽庄花园'
    assert any('子设施' in text and '专项' in text for text in item.knowledge_unknowns)


def test_child_only_visit_inside_garden_has_no_shared_hours_authorization():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name='菽庄花园里的钢琴博物馆', start_time='07:00', end_time='08:00',
                  citation_ids=[row['citation_id']])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '')
    assert any('引用' in error for error in errors)
    assert not any('早于开放' in error for error in errors)
    assert result.days[0].items[0].knowledge_unknowns


def test_parent_inclusion_notation_cannot_swallow_an_unrelated_compound_stop():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name='菽庄花园（含钢琴博物馆）、任意新景点（备注）',
                  citation_ids=[row['citation_id']])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.asyncio
@pytest.mark.parametrize(('source_id', 'name', 'purpose', 'limitation'), [
    ('hulishan-study-route', '中华儿女美术馆', 'historical_route', '历史推荐路线'),
    ('shuzhuang-guide', '港仔后沙滩', 'geographic_relation', '地理关系'),
])
async def test_saved_explanation_retains_citation_purpose_target_and_restrictions(
        source_id, name, purpose, limitation):
    from copy import deepcopy

    from src.domain.entities.trip import Day, TripItem
    from src.infrastructure.llm.knowledge import KnowledgeExplainer

    row = source_evidence(source_id)
    row.update(citation_purpose=purpose, citation_target=name)
    saved = trip()
    saved.days = [Day(items=[TripItem(name=name, knowledge_evidence=[row],
                                    knowledge_unknowns=['该地点具体路段通行条件待核实'])])]
    before = deepcopy(saved.days)
    answer = await KnowledgeExplainer().explain(saved, '为什么安排这里？')
    assert all(text in answer for text in (name, limitation, '现行开放', '预约规则',
                                           '该地点具体路段通行条件待核实'))
    assert saved.days == before


@pytest.mark.parametrize('name', ['胡里山炮台游览', '胡里山炮台参观'])
def test_historical_owner_display_suffix_retains_restricted_purpose_and_facts_isolation(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    row['facts'] = {**row['facts'], 'closed_weekdays': [0], 'opening_time': '12:00',
                    'reservation_required': True, 'full_route_wheelchair_accessible': True}
    result = plan(name=name, citation_ids=[row['citation_id']])
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '') == []
    item = result.days[0].items[0]
    assert item.knowledge_evidence[0]['citation_purpose'] == 'historical_route'
    assert 'opening_time' not in item.knowledge_evidence[0]['facts']
    assert 'reservation_required' not in item.knowledge_evidence[0]['facts']
    assert any('历史推荐路线' in text for text in item.knowledge_unknowns)
    assert any('轮椅' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), '必须全程轮椅可通行'))


@pytest.mark.parametrize(('name', 'source_id'), [
    ('菽庄花园（含任意新景点）', 'shuzhuang-guide'),
    ('厦门市博物馆主馆（含郑成功纪念馆）', 'museum-main-hours'),
    ('菽庄花园（含钢琴博物馆、任意新景点）', 'shuzhuang-guide'),
    ('胡里山炮台（含任意新景点）', 'hulishan-study-route'),
    ('菽庄花园（包含任意新景点）', 'shuzhuang-guide'),
    ('菽庄花园(包括任意新景点)', 'shuzhuang-guide'),
])
def test_inclusion_notation_cannot_authorize_an_unregistered_parent_child_relationship(name, source_id):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence(source_id)
    result = plan(name=name, citation_ids=[row['citation_id']])
    result.days[0].date = '2026-10-27'
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-27': [row]}), '')
    assert any('引用' in error for error in errors)
    assert result.days[0].items[0].knowledge_evidence == []


def test_historical_owner_suffix_fix_does_not_grant_new_cross_object_display_aliases():
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('hulishan-study-route')
    result = plan(name='厦门园林植物园游览', citation_ids=[row['citation_id']])
    assert any('引用' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), ''))


@pytest.mark.parametrize('name', ['菽庄花园（含鼓浪屿钢琴博物馆）', '菽庄花园（含钢琴博物馆）',
                                 '菽庄花园(含鼓浪屿钢琴博物馆)',
                                 ' 菽庄花园（含钢琴博物馆） '])
def test_archived_garden_piano_inclusion_keeps_parent_rules_and_hard_accessibility_boundary(name):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    row = source_evidence('shuzhuang-guide')
    result = plan(name=name, citation_ids=[row['citation_id']])
    assert validate_knowledge(result, KnowledgeBundle({'2026-10-26': [row]}), '') == []
    item = result.days[0].items[0]
    assert item.knowledge_evidence[0]['citation_purpose'] == 'visit_rules'
    assert item.knowledge_evidence[0]['citation_target'] == '菽庄花园'
    assert any('子设施' in text and '专项' in text for text in item.knowledge_unknowns)
    assert any('轮椅' in error for error in validate_knowledge(
        result, KnowledgeBundle({'2026-10-26': [row]}), '必须全程轮椅可通行'))


@pytest.mark.parametrize('negative', [
    '午餐与休整（用餐为主，不安排参观）。',
    '午餐与休整，仅安排用餐，不含参观内容。',
    '餐饮项目仅安排用餐休息，不安排额外参观。',
    '午餐与休息时段，仅安排用餐和休息，不安排观光游览。',
])
@pytest.mark.parametrize('positive', ['', '随后参观主馆。', '先参观主馆，再'])
def test_explicit_no_visit_meal_does_not_hide_a_separate_actual_visit(negative, positive):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    description = (positive + negative if positive.startswith('先') else negative + positive)
    result = plan(name='临家闽南菜', type='restaurant', description=description, citation_ids=[])
    bundle = KnowledgeBundle({'2026-10-26': [evidence()]})
    errors = validate_knowledge(result, bundle, '必须全程轮椅可通行')
    if positive:
        assert any('拆分' in error for error in errors)
        assert any('轮椅' in error for error in errors)
    else:
        assert errors == []
        assert result.days[0].items[0].knowledge_unknowns == []
    assert result.days[0].items[0].knowledge_evidence == []
    # Negating a visit cannot authorize a restaurant to cite museum admission evidence.
    result.days[0].items[0].citation_ids = ['museum-v1-p1']
    assert any('引用' in error for error in validate_knowledge(result, bundle, ''))


@pytest.mark.parametrize('description', [
    ('12:20-13:20 午餐与休息。选择沙坡尾一带用餐，具体餐厅、营业状态、等位与支付情况待现场确认，'
     '不构成对具体商户的推荐；不含参观项目。建议从深田图强文史展厅打车前往，耗时待确认。'),
    ('12:20-13:20 午餐与休息，仅安排用餐休息，不安排参观项目；具体餐厅、营业状态、等位与支付'
     '情况待现场确认。建议从深田图强文史展厅打车前往，耗时待确认。'),
])
@pytest.mark.parametrize('positive', ['', '随后参观主馆。', '先参观主馆，再'])
def test_captured_no_visit_project_meal_keeps_positive_visit_guard(description, positive):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    description = positive + description if positive.startswith('先') else description + positive
    result = TripPlan.model_validate({'days': [{'date': '2026-10-27', 'items': [{
        'type': 'restaurant', 'name': '沙坡尾', 'description': description,
        'start_time': '12:20', 'end_time': '13:20', 'citation_ids': []}]}]})
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-27': [evidence()]}),
                                '必须全程轮椅可通行')
    if positive:
        assert any('拆分' in error for error in errors)
        assert any('轮椅' in error for error in errors)
    else:
        assert errors == []
        assert result.days[0].items[0].knowledge_unknowns == []
    assert result.days[0].items[0].knowledge_evidence == []


@pytest.mark.parametrize(('text', 'required'), [
    ('无硬性无障碍要求', False),
    ('没有硬性无障碍要求。', False),
    ('必须参观厦门市博物馆主馆。没有硬性无障碍要求。', False),
    ('无硬性无障碍要求，但必须全程轮椅可通行', True),
    ('必须全程轮椅可通行。没有硬性无障碍要求。', True),
    ('确保全程无障碍', True),
    ('并非没有硬性无障碍要求', True),
])
def test_explicit_absence_of_hard_accessibility_does_not_hide_positive_requirement(text, required):
    from src.infrastructure.llm.knowledge import hard_accessibility

    assert hard_accessibility(text) is required


@pytest.mark.parametrize('positive', ['', '但必须全程轮椅可通行'])
async def test_actual_api_parsed_no_accessibility_requirement_does_not_block_preflight(monkeypatch, positive):
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.infrastructure.llm import knowledge

    parsed = ParsedRequirement(Destination('厦门', '中国'),
        DateRange(date(2026, 10, 27), date(2026, 10, 28)), TravelPreferences(),
        travelers=['2名成人'], constraints=['无硬性无障碍要求' + positive,
            '需核对官方资料，预约名额及无证据的条件须明确标注待确认'],
        must_visit=['厦门市博物馆主馆', '厦门园林植物园', '菽庄花园', '胡里山炮台'],
        action='confirm')
    # Actual preflight, with no proof of full-route accessibility and no DB/provider.
    gather = AsyncMock(return_value=knowledge.KnowledgeBundle({'2026-10-27': [], '2026-10-28': []}))
    monkeypatch.setattr(knowledge, 'gather_knowledge', gather)
    reason = await knowledge.KnowledgeExplainer().preflight(parsed, None)
    if positive:
        assert '全程轮椅' in reason and '待确认' in reason
    else:
        assert reason is None
    assert gather.await_count == 1


@pytest.mark.parametrize('description', [
    ('午餐，人均消费适中。从厦门市博物馆主馆打车前往中山路一带约20分钟，所需时间仅为估计，'
     '需按当日路况确认。只安排用餐，不附加参观内容。'),
    ('仅安排用餐与休息，不含任何参观内容。选择中等价位的本地小吃店，以现场营业与排队情况为准；'
     '到此处的交通耗时未取得证据，属估计值，需按当日路况确认。'),
])
@pytest.mark.parametrize('positive', ['', '随后参观主馆。', '先参观主馆，再'])
def test_actual_api_no_additional_or_any_visit_meal_preserves_positive_guard(description, positive):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    description = positive + description if positive.startswith('先') else description + positive
    result = plan(name='本地小吃店', type='restaurant', description=description, citation_ids=[])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}),
                                '必须全程轮椅可通行')
    if positive:
        assert any('拆分' in error for error in errors)
        assert any('轮椅' in error for error in errors)
    else:
        assert errors == []
        assert result.days[0].items[0].knowledge_unknowns == []
    assert result.days[0].items[0].knowledge_evidence == []


@pytest.mark.parametrize('description', ['午餐，并非不附加参观内容。', '午餐，并非不含任何参观内容。'])
def test_double_negated_meal_exclusion_still_requires_separate_visit(description):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    result = plan(name='本地小吃店', type='restaurant', description=description, citation_ids=[])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}), '')
    assert any('拆分' in error for error in errors)


@pytest.mark.parametrize(('name', 'description'), [
    ('佳丽海鲜大酒楼', '午餐与休息（非参观项目）。2名成人用餐，中等预算，建议点3—4道菜。'),
    ('黄则和花生汤', '晚餐与休息（非参观项目）。2名成人用餐，中等预算，可点花生汤、烧肉粽、沙茶面等本地小吃。'),
    ('褚家园咖啡馆', '午餐与休息（非参观项目）。2名成人用餐，中等预算。'),
    ('吴再添小吃店', '晚餐与休息（非参观项目）。2名成人用餐，中等预算，可点芋包、烧肉粽、沙茶面等本地小吃。'),
])
@pytest.mark.parametrize('clause', ['', '随后参观主馆。', '先参观主馆，再', 'double_negative'])
def test_actual_api_nominal_non_visit_meals_preserve_positive_and_double_negative_guards(name, description, clause):
    from src.infrastructure.llm.knowledge import KnowledgeBundle, validate_knowledge

    if clause == 'double_negative':
        description = description.replace('非参观项目', '并非非参观项目')
    elif clause.startswith('先'):
        description = clause + description
    else:
        description += clause
    result = plan(name=name, type='restaurant', description=description, citation_ids=[])
    errors = validate_knowledge(result, KnowledgeBundle({'2026-10-26': [evidence()]}),
                                '必须全程轮椅可通行')
    if clause:
        assert any('拆分' in error for error in errors)
        assert any('轮椅' in error for error in errors)
    else:
        assert errors == []
        assert result.days[0].items[0].knowledge_unknowns == []
    assert result.days[0].items[0].knowledge_evidence == []


@pytest.mark.parametrize(('text', 'required'), [
    ('无障碍信息未知就注明', False),
    ('不声称任何全程轮椅保证', False),
    ('无需保证全程轮椅通行', False),
    ('不要求全程无障碍', False),
    ('必须九点到达，顺便了解无障碍设施', False),
    ('必须参观植物园。无障碍信息未知就注明', False),
    ('无需保证全程轮椅通行，但必须确保入口无障碍', True),
    ('无障碍信息未知就注明，但必须全程轮椅可通行', True),
    ('轮椅通行是硬性要求', True),
    ('必须全程轮椅可通行', True),
])
def test_accessibility_requirement_respects_clauses_and_negation(text, required):
    from src.infrastructure.llm.knowledge import hard_accessibility

    assert hard_accessibility(text) is required


@pytest.mark.parametrize('text', [
    '必须全程轮椅可通行，无需预约',
    '必须全程轮椅可通行且无需预约',
    '无需预约的路线必须全程轮椅可通行',
    '不需要门票但必须确保全程无障碍',
])
def test_unrelated_negation_does_not_cancel_required_accessibility(text):
    from src.infrastructure.llm.knowledge import hard_accessibility

    assert hard_accessibility(text)


@pytest.mark.parametrize(('text', 'required'), [
    ('不声称任何全程轮椅保证', False),
    ('无需保证全程轮椅通行', False),
    ('必须九点到达，顺便了解无障碍设施', False),
    ('无障碍信息未知就注明，但必须全程轮椅可通行', True),
])
async def test_accessibility_preflight_and_candidate_validation_agree(monkeypatch, text, required):
    from src.domain.value_objects.preferences import TravelPreferences
    from src.domain.value_objects.requirement import ParsedRequirement
    from src.infrastructure.llm import knowledge

    row = evidence()
    row['facts'] = {}
    bundle = knowledge.KnowledgeBundle({'2026-10-26': [row]})
    monkeypatch.setattr(knowledge, 'gather_knowledge', AsyncMock(return_value=bundle))
    parsed = ParsedRequirement(Destination('厦门', '中国'),
        DateRange(date(2026, 10, 26), date(2026, 10, 26)), TravelPreferences(),
        travelers=['两名成人'], constraints=[text], must_visit=['厦门市博物馆主馆'])
    reason = await knowledge.KnowledgeExplainer().preflight(parsed, None)
    result = plan(citation_ids=[row['citation_id']])
    errors = knowledge.validate_knowledge(result, bundle, text)
    assert bool(reason) is required
    assert any('全程轮椅' in error for error in errors) is required
    assert any('全程轮椅' in unknown for unknown in result.days[0].items[0].knowledge_unknowns)
