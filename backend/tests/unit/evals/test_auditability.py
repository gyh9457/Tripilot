import json
from copy import deepcopy
from pathlib import Path

import pytest

from evals.travel_knowledge import runner


def case(**fixture):
    return {'case_id': 'audit-dev', 'kind': 'planning', 'split': 'dev',
            'query': '安排植物园', 'expected_source_ids': [],
            'execution_fixture': {'date': '2026-10-27', 'start_time': '10:00',
                                  'end_time': '11:00', 'name': '厦门植物园', **fixture}}


@pytest.mark.asyncio
async def test_rejected_candidates_retain_each_round_and_safe_validation(monkeypatch):
    from litellm import ModelResponse

    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph
    monkeypatch.setattr(settings, 'llm_api_key', 'test-only')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    async def fake(*args, **kwargs):
        return ModelResponse(choices=[{'message': {'role': 'assistant', 'content': json.dumps({
            'days': [{'date': '2026-10-27', 'items': []}],
            'description': 'api_key=sk-private-secret'})}}])
    monkeypatch.setattr(graph.client, 'llm_chat', fake)
    result = await runner.run_planning_case(case(), mode='model', knowledge_enabled=False)
    assert result['outcome'] == 'validation_rejected'
    assert len(result['candidate_audit']['rounds']) == 2
    assert all(r['candidate']['days'][0]['items'] == [] and r['validation_errors']
               for r in result['candidate_audit']['rounds'])
    assert 'sk-private-secret' not in json.dumps(result)


@pytest.mark.asyncio
async def test_suite_checkpoint_is_safe_partial_and_counts_completed(monkeypatch):
    snapshots = []
    async def fake(*args, **kwargs):
        return {'case_id': 'audit-dev', 'outcome': 'execution_error', 'token': 'secret'}
    monkeypatch.setattr(runner, 'run_planning_case', fake)
    report = await runner.run_suite([case()], mode='contract', checkpoint=lambda r: snapshots.append(deepcopy(r)))
    assert snapshots[0]['completed_at'] is None
    assert snapshots[0]['progress']['completed'] == 1
    assert snapshots[0]['cases'][0]['token'] == '[REDACTED]'
    assert report['completed_at']


def test_pending_packet_preserves_citation_restrictions_and_rejected_candidate(tmp_path):
    from evals.travel_knowledge.audit import write_review_packet
    evidence = {'citation_id': 'ref', 'excerpt': '历史线路包含甲地', 'citation_purpose': 'historical_route', 'citation_target': '甲地'}
    report = {'cases': [{'case_id': 'a', 'query': '为什么去甲地？', 'outcome': 'validation_rejected',
        'candidate_audit': {'rounds': [{'candidate': {'days': [{'items': [{'name': '甲地', 'description': '可参观。需预约。',
            'knowledge_evidence': [evidence], 'knowledge_unknowns': ['现行规则未知']}]}]}, 'validation_errors': ['拒绝']}]}}]}
    write_review_packet(report, tmp_path / 'review')
    packet = json.loads((tmp_path / 'review.json').read_text())
    assert packet['reviewer'] is None and packet['status'] == 'pending_human_review'
    assert packet['claim_extraction_complete'] is False
    assert packet['cases'][0]['claims'][0]['support_status'] is None
    assert 'historical_route' in (tmp_path / 'review.md').read_text()
    assert '历史线路包含甲地' in (tmp_path / 'review.md').read_text()
    assert '现行规则未知' in (tmp_path / 'review.md').read_text()


def test_bounded_audit_never_keeps_unbounded_or_secret_payloads():
    from evals.travel_knowledge.audit import bounded_record
    value = bounded_record({'token': 'sensitive', 'text': 'api_key=sk-abcdefghijk ' + 'x' * 100000})
    assert value['truncated'] is True
    assert len(json.dumps(value)) < 34000
    assert 'sensitive' not in json.dumps(value) and 'sk-abcdefghijk' not in json.dumps(value)


@pytest.mark.asyncio
async def test_saved_explanation_uses_real_path_without_mutation():
    result = await runner.run_planning_case(case(scenario='explanation', saved_items=[{
        'name': '厦门植物园', 'start_time': '10:00', 'end_time': '11:00',
        'knowledge_evidence': [], 'knowledge_unknowns': ['路线通行未知']}]))
    assert result['execution_route'] == 'KnowledgeExplainer.explain'
    assert result['outcome'] == 'explanation_returned'
    assert result['snapshot_unchanged'] is True
    assert result['llm_calls'] == 0


@pytest.mark.asyncio
async def test_declared_date_range_and_requirements_reach_graph(monkeypatch):
    from src.infrastructure.llm import graph
    from src.infrastructure.llm.schemas import TripPlan
    seen = {}
    async def plan(trip, context):
        seen.update(days=trip.date_range.num_days, constraints=context.requirement.constraints)
        return TripPlan(days=[]), None
    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    result = await runner.run_planning_case(case(end_date='2026-10-28', constraints=['每天休息'], scenario='full_revision'))
    assert seen == {'days': 2, 'constraints': ['每天休息']}
    assert result['intended_scenario'] == 'full_revision'
    assert result['execution_route'] == 'graph.plan_itinerary'
    assert result['api_publication_exercised'] is False


@pytest.mark.asyncio
async def test_embedding_usage_recorded_as_observed_separate_scope(monkeypatch):
    from unittest.mock import AsyncMock

    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph, knowledge
    from src.infrastructure.llm.schemas import TripPlan
    monkeypatch.setattr(settings, 'llm_api_key', 'test-only')
    monkeypatch.setattr(settings, 'llm_base_url', 'http://127.0.0.1:9')
    retriever = AsyncMock()
    retriever.retrieve.return_value = []
    retriever.last_retrieval_stats = {'provider_requests': 1, 'provider_tokens': 9, 'retrieval_mode': 'hybrid'}
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    async def plan(trip, context):
        observed = knowledge.get_knowledge_retriever()
        assert observed is not None
        await observed.retrieve('厦门', [], '查询')
        return TripPlan(days=[]), None
    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    result = await runner.run_planning_case(case(), mode='model')
    assert result['embedding_usage']['provider_tokens'] == 9
    assert result['embedding_usage']['provider_cost'] is None
    assert result['embedding_usage']['retrieval_calls'] == 1


def test_metadata_freezes_code_without_exposing_settings_secrets(monkeypatch):
    from src.infrastructure.config import settings
    monkeypatch.setattr(settings, 'llm_api_key', 'private-secret')
    metadata = runner.evaluation_metadata()
    assert len(metadata['code_content_digest']) == 64
    assert metadata['source_versions']
    assert 'private-secret' not in json.dumps(metadata)


def test_cli_writes_incremental_and_review_packet_without_stdout_noise(monkeypatch, tmp_path, capsys):
    import sys

    from evals.travel_knowledge.run import main
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps({'version': 'test', 'cases': [case()]}))
    output = tmp_path / 'run.json'
    prefix = tmp_path / 'review'
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'contract', '--cases-file', str(path),
        '--output', str(output), '--review-packet', str(prefix)])
    main()
    assert json.loads(output.with_suffix('.progress.json').read_text())['completed_at'] is None
    assert json.loads(output.read_text())['completed_at']
    assert json.loads(prefix.with_suffix('.json').read_text())['reviewer'] is None
    assert capsys.readouterr().out == ''


def test_case_file_requires_explicit_final_planning_inputs(tmp_path):
    from evals.travel_knowledge.run import load_case_set
    path = tmp_path / 'cases.json'
    data = {'version': 'xiamen-final-v3', 'fixture_contract': 'explicit-v1', 'cases': [case()]}
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match='Invalid evaluation'):
        load_case_set(path)


def test_review_cli_can_build_packet_from_existing_report_without_execution(monkeypatch, tmp_path):
    import sys

    from evals.travel_knowledge.run import main
    path = tmp_path / 'run.json'
    path.write_text(json.dumps({'cases': [{'case_id': 'existing', 'outcome': 'execution_error'}]}))
    prefix = tmp_path / 'review'
    monkeypatch.setattr(sys, 'argv', ['eval', '--review-report', str(path), '--review-packet', str(prefix)])
    main()
    assert json.loads(prefix.with_suffix('.json').read_text())['cases'][0]['case_id'] == 'existing'


def test_final_case_set_has_balanced_declared_splits_and_scope_annotations():
    from evals.travel_knowledge.run import load_case_set
    data = load_case_set(Path(runner.__file__).with_name('cases-final-v3.json'))
    assert len(data['cases']) == 60
    for split, total, retrieval_positive in [('dev', 40, 20), ('holdout', 20, 6)]:
        cases = [c for c in data['cases'] if c['split'] == split]
        assert len(cases) == total
        planning = [c for c in cases if c['kind'] == 'planning']
        assert len(planning) == 10
        assert {c['execution_fixture']['scenario'] for c in planning} == {'initial', 'full_revision', 'partial_revision', 'explanation'}
        assert sum(bool(c['expected_source_ids']) for c in cases if c['kind'] == 'retrieval') == retrieval_positive
        assert all(c['annotation_origin'] == 'agent_authored_not_human_reviewed' for c in cases)
    assert any(c.get('citation_scope_expectations') for c in data['cases'])


def test_packet_handles_unparseable_candidate_without_fabricating_claims(tmp_path):
    from evals.travel_knowledge.audit import write_review_packet
    report = {'cases': [{'case_id': 'invalid', 'candidate_audit': {'rounds': [
        {'candidate': None, 'validation_errors': ['invalid schema']}]}}]}
    write_review_packet(report, tmp_path / 'review')
    assert json.loads((tmp_path / 'review.json').read_text())['cases'][0]['claims'] == []


@pytest.mark.asyncio
async def test_full_revision_passes_declared_existing_snapshot_to_graph(monkeypatch):
    from src.infrastructure.llm import graph
    from src.infrastructure.llm.schemas import TripPlan
    seen = {}
    async def plan(trip, context):
        seen['name'] = trip.days[0].items[0].name
        seen['context'] = context.trip_summary
        return TripPlan(days=[]), None
    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    result = await runner.run_planning_case(case(scenario='full_revision', saved_items=[{
        'name': '原地点', 'start_time': '09:00', 'end_time': '11:00'}]))
    assert seen['name'] == '原地点' and seen['context']
    assert result['original_plan']['days'][0]['items'][0]['name'] == '原地点'


def test_large_candidate_does_not_hide_validation_feedback_and_audit_is_capped():
    from evals.travel_knowledge.audit import CandidateAudit
    audit = CandidateAudit()
    for _ in range(10):
        audit.record({'description': 'x' * 100000}, ['closed'], stage='validation')
    result = audit.report()
    assert len(result['rounds']) == 8 and result['omitted_rounds'] == 2
    assert result['rounds'][0]['validation_errors'] == ['closed']
    assert result['rounds'][0]['candidate']['truncated'] is True


@pytest.mark.asyncio
async def test_final_dev_contract_routes_are_exercised_under_external_guard(tmp_path):
    from evals.travel_knowledge.audit import write_review_packet
    from evals.travel_knowledge.run import load_case_set
    data = load_case_set(Path(runner.__file__).with_name('cases-final-v3.json'))
    cases = [c for c in data['cases'] if c['split'] == 'dev']
    report = await runner.run_suite(cases, mode='contract')
    assert len(report['cases']) == 10
    assert not any(r['outcome'] == 'execution_error' for r in report['cases'])
    explanations = [r for r in report['cases'] if r['execution_route'] == 'KnowledgeExplainer.explain']
    assert len(explanations) == 2 and all(r['snapshot_unchanged'] for r in explanations)
    assert sum(r['execution_route'] == 'revision_planner.generate_revision' for r in report['cases']) == 2
    write_review_packet(report, tmp_path / 'final-dev-review')
    packet = json.loads((tmp_path / 'final-dev-review.json').read_text())
    closure = next(row for row in packet['cases'] if row['case_id'] == 'final-dev-p02')
    assert '更换景点' in closure['answer']


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['contract', 'model'])
@pytest.mark.parametrize('case_id', ['final-dev-p02', 'final-dev-p05'])
async def test_clarification_cases_use_preflight_without_chat(monkeypatch, mode, case_id):
    from unittest.mock import AsyncMock

    from evals.travel_knowledge.automation import check_gate
    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph, knowledge

    data = json.loads(Path(runner.__file__).with_name('cases-final-v3.json').read_text())
    probe = next(row for row in data['cases'] if row['case_id'] == case_id)
    chat = AsyncMock(side_effect=AssertionError('Preflight should not call the chat model'))
    monkeypatch.setattr(graph.client, 'llm_chat', chat)
    monkeypatch.setattr(settings, 'llm_api_key', '')
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', runner.SnapshotRetriever)

    on = await runner.run_planning_case(probe, mode=mode, knowledge_enabled=True)
    off = await runner.run_planning_case(probe, mode=mode, knowledge_enabled=False)
    assert on['execution_route'] == off['execution_route'] == 'KnowledgeExplainer.preflight'
    assert on['outcome'] == 'clarification_returned' and off['outcome'] == 'preflight_continues'
    assert all(text in on['clarification'] for text in probe['execution_fixture']['preflight_expected_reply'])
    assert off['clarification'] is None
    assert on['snapshot_unchanged'] and off['snapshot_unchanged']
    assert on['llm_calls'] == off['llm_calls'] == 0
    assert 'plan' not in on and 'plan' not in off
    if mode == 'model':
        chat.assert_not_awaited()
    assert not check_gate({'mode': mode, 'cases': [on, off]}, require_complete=True)


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['contract', 'model'])
async def test_preflight_gate_rejects_missing_expected_evidence(monkeypatch, mode):
    from evals.travel_knowledge.automation import check_gate
    from src.infrastructure.llm import knowledge

    data = json.loads(Path(runner.__file__).with_name('cases-final-v3.json').read_text())
    probe = next(row for row in data['cases'] if row['case_id'] == 'final-dev-p05')

    async def no_evidence(*args, **kwargs):
        return []

    monkeypatch.setattr(runner.SnapshotRetriever, 'retrieve', no_evidence)
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', runner.SnapshotRetriever)
    row = await runner.run_planning_case(probe, mode=mode)
    assert row['outcome'] == 'preflight_expectation_failed'
    assert row['clarification']  # The response alone cannot prove the retrieval check ran successfully.
    assert row['validation_errors'] == ['Preflight did not retrieve the expected sources']
    assert check_gate({'mode': mode, 'cases': [row]}, require_complete=True)


def test_live_preflight_requires_an_actor_without_chat_configuration(monkeypatch, tmp_path):
    import sys
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from evals.travel_knowledge import automation
    from evals.travel_knowledge.run import main
    from src.application.model_actor import current_model_actor
    from src.infrastructure.config import settings
    from src.infrastructure.llm import knowledge

    data = json.loads(Path(runner.__file__).with_name('cases-final-v3.json').read_text())
    data['cases'] = [row for row in data['cases'] if row['case_id'] == 'final-dev-p02']
    cases, output = tmp_path / 'cases.json', tmp_path / 'report.json'
    cases.write_text(json.dumps(data))
    actor = uuid4()

    class ActorCheckedRetriever(runner.SnapshotRetriever):
        async def retrieve(self, *args, **kwargs):
            assert current_model_actor() == actor
            return await super().retrieve(*args, **kwargs)

    validate_actor = AsyncMock()
    monkeypatch.setattr(automation, 'validate_actor', validate_actor)
    monkeypatch.setattr(automation, 'capture_index_manifest', AsyncMock(return_value={'status': 'captured'}))
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', ActorCheckedRetriever)
    monkeypatch.setattr(settings, 'knowledge_enabled', True)
    monkeypatch.setattr(settings, 'llm_api_key', '')
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'model', '--cases-file', str(cases),
                                    '--actor-user-id', str(actor), '--output', str(output), '--require-complete'])
    main()
    report = json.loads(output.read_text())
    assert report['gate']['status'] == 'passed' and report['cases'][0]['llm_calls'] == 0
    validate_actor.assert_awaited_once_with(actor)


@pytest.mark.asyncio
async def test_explanation_preserves_saved_citation_index_in_contract_report():
    data = json.loads(Path(runner.__file__).with_name('cases-final-v3.json').read_text())
    probe = next(c for c in data['cases'] if c['split'] == 'dev' and c.get('execution_fixture', {}).get('scenario') == 'explanation')
    result = await runner.run_planning_case(probe)
    assert result['evidence_sources']
    assert set(result['evidence_sources']) == {r['citation_id'] for r in result['evidence']}


@pytest.mark.asyncio
async def test_final_validation_error_is_bounded_and_redacted(monkeypatch):
    from src.infrastructure.llm import graph
    async def reject(*args, **kwargs):
        raise graph.ItineraryPlanError(['api_key=sk-private-secret ' + 'x' * 100000])
    monkeypatch.setattr(graph, 'plan_itinerary', reject)
    result = await runner.run_planning_case(case())
    assert result['validation_errors']['truncated'] is True
    assert 'sk-private-secret' not in json.dumps(result)
    assert len(json.dumps(result['validation_errors'])) < 34000


def test_audit_redaction_preserves_public_citations_and_removes_real_secrets(tmp_path):
    from base64 import urlsafe_b64encode

    from evals.travel_knowledge.audit import bounded_record, write_json, write_review_packet

    encode = lambda value: urlsafe_b64encode(json.dumps(value).encode()).decode().rstrip('=')
    jwt = encode({'alg': 'HS256', 'typ': 'JWT'}) + '.' + encode({'sub': 'private'}) + '.signature'
    urls = ['https://www.xiamenbg.cn/Home/yyzn2', 'https://wlj.xm.gov.cn/zwgk/bmdt/example.htm',
            'https://www.glyylq.cn/article.php?id=157']
    citation = 'botanical-visit-rules:abcdef123456:p001:qwen3.7-text-embedding-flash-1024-v1'
    evidence = {'citation_id': citation, 'url': urls[0], 'excerpt': '公开资料'}
    value = {'cases': [{'case_id': 'public', 'explanation': '\n'.join(urls), 'evidence': [evidence]}],
             'token': 'secret-token', 'notes': f'Bearer bearer-private {jwt}\napi_key=sk-private-12345',
             'connection': 'https://user:private-password@example.com?token=private-query',
             'cookie': 'private-cookie'}
    safe = bounded_record(value)
    write_json(tmp_path / 'report.json', value)
    write_review_packet(value, tmp_path / 'review')
    serialized = json.dumps(safe) + (tmp_path / 'report.json').read_text()
    for public in [*urls, citation]:
        assert public in serialized
        assert public in (tmp_path / 'review.json').read_text()
        assert public in (tmp_path / 'review.md').read_text()
    assert all(secret not in serialized for secret in [jwt, 'bearer-private', 'secret-token',
        'sk-private-12345', 'private-password', 'private-query', 'private-cookie'])


@pytest.mark.asyncio
async def test_rejected_partial_keeps_resolved_scope_and_review_context():
    from evals.travel_knowledge.audit import review_packet

    data = json.loads(Path(runner.__file__).with_name('cases-final-v3.json').read_text())
    probe = next(c for c in data['cases'] if c['case_id'] == 'final-dev-p08')
    row = await runner.run_planning_case(probe)
    assert row['outcome'] == 'validation_rejected'
    assert row['revision_scope'] and row['original_plan']['days']
    packet = review_packet({'cases': [row]})['cases'][0]
    for field in ('revision_scope', 'original_plan', 'declared_inputs', 'execution_route'):
        assert packet[field] == row[field]
