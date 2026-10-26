from unittest.mock import AsyncMock
from uuid import uuid4

import pytest


def test_actor_resolution_requires_one_configured_identity():
    from evals.travel_knowledge.automation import resolve_actor
    actor = uuid4()
    assert resolve_actor(None, str(actor)) == actor
    assert resolve_actor(actor, '') == actor
    with pytest.raises(ValueError):
        resolve_actor(None, '')
    with pytest.raises(ValueError):
        resolve_actor(None, f'{actor},{uuid4()}')


@pytest.mark.asyncio
async def test_actor_context_wraps_execution_after_validation(monkeypatch):
    from evals.travel_knowledge import automation
    from src.application.model_actor import current_model_actor
    actor = uuid4()
    validated = AsyncMock()
    monkeypatch.setattr(automation, 'validate_actor', validated)
    async def execute():
        assert current_model_actor() == actor
        return 'done'
    assert await automation.execute_as_actor(execute, actor) == 'done'
    validated.assert_awaited_once_with(actor)
    validated.side_effect = ValueError('inactive')
    call = AsyncMock()
    with pytest.raises(ValueError):
        await automation.execute_as_actor(call, actor)
    call.assert_not_awaited()


@pytest.mark.asyncio
async def test_model_fixed_map_and_actual_evidence_are_recorded(monkeypatch):
    from evals.travel_knowledge import runner
    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph
    from src.infrastructure.llm.schemas import TripPlan
    monkeypatch.setattr(settings, 'llm_api_key', 'fake')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    async def plan(trip, context):
        async with graph.amap_bridge.open_session() as session:
            assert session is None
        result = TripPlan.model_validate({'days':[{'date':'2026-10-27','items':[{
            'name':'厦门植物园','knowledge_evidence':[{'citation_id':'real-id','source_id':'actual-source'}]}]}]})
        return result, None
    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    case={'case_id':'dev-probe','query':'去植物园','expected_source_ids':[],
          'execution_fixture':{'date':'2026-10-27','start_time':'10:00','end_time':'11:00'}}
    result=await runner.run_planning_case(case, mode='model')
    assert result['map_mode']=='fixed_unavailable'
    assert result['evidence_sources']=={'real-id':'actual-source'}


@pytest.mark.asyncio
async def test_revision_rule_rejection_is_not_execution_failure(monkeypatch):
    from evals.travel_knowledge.runner import run_planning_case
    from src.domain.services.itinerary_revision import RevisionValidationError
    from src.infrastructure.llm import revision_planner
    monkeypatch.setattr(revision_planner, 'generate_revision', AsyncMock(side_effect=RevisionValidationError('rule rejected')))
    case={'case_id':'knowledge-060','query':'换成植物园','expected_source_ids':[],
          'execution_fixture':{'date':'2026-10-27','start_time':'10:00','end_time':'11:00'}}
    result=await run_planning_case(case)
    assert result['outcome']=='validation_rejected'
    assert result['validation_errors']==['rule rejected']


@pytest.mark.asyncio
async def test_model_rejected_plan_retains_actual_retrieval_evidence(monkeypatch):
    from evals.travel_knowledge import runner
    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph, knowledge

    monkeypatch.setattr(settings, 'llm_api_key', 'fake')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    row = {'citation_id':'actual-id', 'source_id':'official', 'excerpt':'闭馆规则'}
    retriever = AsyncMock()
    retriever.retrieve.return_value = [row]
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    async def rejected(trip, context):
        observed = knowledge.get_knowledge_retriever()
        assert observed is not None
        await observed.retrieve('厦门', ['厦门市博物馆主馆'], '闭馆')
        raise graph.ItineraryPlanError(['closed'])
    monkeypatch.setattr(graph, 'plan_itinerary', rejected)
    case={'case_id':'dev-probe','query':'去博物馆','expected_source_ids':[],
          'execution_fixture':{'date':'2026-10-27','start_time':'10:00','end_time':'11:00'}}
    result=await runner.run_planning_case(case, mode='model')
    assert result['outcome']=='validation_rejected'
    assert result['evidence']==[row]
    assert result['evidence_sources']=={'actual-id':'official'}
    assert result['usage_scope']=='chat_response_usage_and_observed_retriever_stats'


def test_cli_actor_validation_precedes_model_call_and_records_identity(monkeypatch, tmp_path):
    import json
    import sys

    from evals.travel_knowledge import automation, runner
    from evals.travel_knowledge.run import main
    from src.application.model_actor import current_model_actor
    from src.infrastructure.config import settings

    actor = uuid4()
    monkeypatch.setattr(settings, 'llm_api_key', 'fake')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    validate = AsyncMock()
    monkeypatch.setattr(automation, 'validate_actor', validate)
    async def execute(cases, **kwargs):
        assert current_model_actor() == actor
        assert kwargs['map_mode'] == 'fixed_unavailable'
        return {'mode':'model','map_mode':'fixed_unavailable','cases':[]}
    model = AsyncMock(side_effect=execute)
    monkeypatch.setattr(runner, 'run_suite', model)
    output = tmp_path / 'run.json'
    monkeypatch.setattr(sys, 'argv', ['eval','--mode','model','--actor-user-id',str(actor),'--output',str(output)])
    main()
    assert json.loads(output.read_text())['actor_user_id'] == str(actor)
    validate.assert_awaited_once_with(actor)
    model.reset_mock()
    validate.side_effect = ValueError('The evaluation actor does not exist or is inactive')
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    model.assert_not_awaited()


def test_cli_live_map_is_rejected_before_execution_for_other_modes(monkeypatch, tmp_path):
    import sys

    from evals.travel_knowledge import runner
    from evals.travel_knowledge.run import main

    model = AsyncMock()
    monkeypatch.setattr(runner, 'run_suite', model)
    monkeypatch.setattr(sys, 'argv', ['eval','--mode','contract','--map-mode','live','--output',str(tmp_path/'run.json')])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    model.assert_not_awaited()


def test_cases_file_schema_and_provenance(tmp_path):
    import hashlib
    import json

    from evals.travel_knowledge.run import load_case_set

    path=tmp_path/'cases.json'
    path.write_text(json.dumps({'version':'review-v2','annotation_status':'pending_human_review','cases':[
        {'case_id':'a','split':'dev','kind':'retrieval','query':'问题','expected_source_ids':[]}]}))
    data=load_case_set(path)
    rows=data["cases"]
    provenance={"case_set_version":data["version"],"annotation_status":data["annotation_status"],
                "case_file_sha256":hashlib.sha256(path.read_bytes()).hexdigest()}
    assert rows[0]['case_id']=='a'
    assert provenance=={'case_set_version':'review-v2','annotation_status':'pending_human_review',
                       'case_file_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
    content=json.loads(path.read_text());content['cases'].append(content['cases'][0]);path.write_text(json.dumps(content))
    with pytest.raises(ValueError):
        load_case_set(path)


def test_invalid_cases_file_is_rejected_before_provider_execution(monkeypatch, tmp_path, capsys):
    import sys

    from evals.travel_knowledge import runner
    from evals.travel_knowledge.run import main

    cases=tmp_path/'bad.json';cases.write_text('{"cases":[{"query":"PRIVATE_CONTENT_SENTINEL"}]}')
    execute=AsyncMock();monkeypatch.setattr(runner,'run_suite',execute)
    monkeypatch.setattr(sys,'argv',['eval','--mode','model','--cases-file',str(cases),'--output',str(tmp_path/'out.json')])
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code==2
    execute.assert_not_awaited()
    assert 'PRIVATE_CONTENT_SENTINEL' not in capsys.readouterr().err


def test_metadata_records_effective_model_and_worker_deadlines(monkeypatch):
    from evals.travel_knowledge.runner import evaluation_metadata
    from src.infrastructure.config import settings
    monkeypatch.setattr(settings, 'model_timeout_seconds', 300)
    monkeypatch.setattr(settings, 'planning_job_timeout_seconds', 900)
    metadata = evaluation_metadata()
    assert metadata['model_timeout_seconds'] == 300
    assert metadata['planning_job_timeout_seconds'] == 900


@pytest.mark.asyncio
@pytest.mark.parametrize('second_total', [None, '10', True, float('nan')])
async def test_chat_token_aggregate_stays_unknown_if_any_response_lacks_numeric_total(monkeypatch, second_total):
    from types import SimpleNamespace

    from evals.travel_knowledge import runner
    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph
    from src.infrastructure.llm.schemas import TripPlan

    monkeypatch.setattr(settings, 'llm_api_key', 'fake')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    usages = [{'total_tokens': 7}, {'prompt_tokens': 10}]
    if second_total is not None:
        usages[1]['total_tokens'] = second_total
    responses = iter(usages)
    async def fake_chat(*args, **kwargs):
        return SimpleNamespace(usage=next(responses))
    async def plan(trip, context):
        await graph.client.llm_chat([])
        await graph.client.llm_chat([])
        return TripPlan(days=[]), None
    monkeypatch.setattr(graph.client, 'llm_chat', fake_chat)
    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    case = {'case_id': 'usage-dev', 'query': '去植物园', 'expected_source_ids': [],
            'execution_fixture': {'date': '2026-10-27', 'start_time': '10:00', 'end_time': '11:00'}}
    row = await runner.run_planning_case(case, mode='model', knowledge_enabled=False)
    assert row['usage']['provider_tokens'] is None
    assert row['usage']['known_token_subtotal'] == 7
    assert row['usage']['status'] == 'partially_reported'
    assert row['usage']['responses'] == usages
    assert row['usage']['provider_cost'] is None
    assert row['chat_usage_coverage']['responses_with_total_tokens'] == 1
    assert row['chat_usage_coverage']['unreported_total_token_calls'] == 1
