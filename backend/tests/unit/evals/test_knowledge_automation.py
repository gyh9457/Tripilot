import pytest

from evals.travel_knowledge.automation import check_gate, enrich_report


def test_gate_rejects_unmeasured_and_incomplete_retrieval():
    report = {'mode': 'retrieval', 'cases': [{'status': 'not_run'}],
              'summary': {'hybrid': {'hit_at_5': None, 'recall_at_5': None}}}
    assert check_gate(report, min_hit=0.8)
    report['cases'] = [{'status': 'scored'}, {'status': 'execution_error'}]
    report['summary']['hybrid'] = {'hit_at_5': 1.0, 'recall_at_5': 1.0}
    assert check_gate(report, min_hit=0.8)


def test_gate_checks_each_strategy_and_rejects_missing_baseline():
    report = {'mode': 'retrieval', 'cases': [
        {'status': 'scored', 'strategy': 'hybrid', 'actual_modes': ['hybrid']},
        {'status': 'scored', 'strategy': 'vector', 'actual_modes': ['vector']}], 'summary': {
        'hybrid': {'hit_at_5': 1.0, 'recall_at_5': 0.9},
        'vector': {'hit_at_5': 0.5, 'recall_at_5': 0.5}}}
    assert check_gate(report, min_hit=0.8)
    assert not check_gate(report, min_recall=0.5)
    assert check_gate(report, max_recall_drop=0.05)
    report['comparison'] = {'comparable': True, 'metrics': [
        {'strategy': 'hybrid', 'metric': 'recall_at_5', 'delta': -0.1}]}
    assert check_gate(report, max_recall_drop=0.05)


def test_contract_execution_outcome_is_not_quality_metric():
    report = {'mode': 'contract', 'cases': [{'outcome': 'validation_rejected'}]}
    assert not check_gate(report, require_complete=True)
    assert check_gate(report, min_hit=0.8)


def test_quality_gate_fails_when_database_index_changed_during_run():
    report = {'mode': 'retrieval', 'cases': [{'status': 'scored'}],
              'index_manifest_stable': False,
              'summary': {'hybrid': {'hit_at_5': 1.0, 'recall_at_5': 1.0}}}
    assert check_gate(report, min_hit=0.8)


def test_enrichment_adds_case_context_without_claiming_human_review():
    report = {'cases': [{'case_id': 'c', 'status': 'not_run'}]}
    enriched = enrich_report(report, [{'case_id': 'c', 'query': '什么时候闭馆？',
                                     'expected_source_ids': ['official'], 'expected_behavior': '说明闭馆日'}],
                             configuration={'embedding_model': 'test'}, split='dev')
    assert enriched['cases'][0]['query'] == '什么时候闭馆？'
    assert enriched['cases'][0]['expected_source_ids'] == ['official']
    assert enriched['configuration']['embedding_model'] == 'test'
    assert enriched['semantic_review_status'] == 'pending_human_review'
    assert enriched['case_digest']


def test_cli_archives_failed_gate_and_exits_nonzero(tmp_path, monkeypatch):
    import json
    import sys

    from evals.travel_knowledge.run import main
    from src.infrastructure.config import settings
    from src.infrastructure.evaluations.repository import FileKnowledgeEvaluationRepository

    monkeypatch.setattr(settings, 'knowledge_eval_report_dir', str(tmp_path / 'reports'))
    monkeypatch.setattr(settings, 'knowledge_enabled', False)
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'retrieval', '--publish', '--min-hit-at-5', '0.8'])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 2
    files = list((tmp_path / 'reports').glob('*.json'))
    assert len(files) == 1
    record = json.loads(files[0].read_text())
    assert record['report']['gate']['status'] == 'failed'
    assert record['report']['cases'][0]['query']
    assert FileKnowledgeEvaluationRepository(tmp_path / 'reports').list_runs()


def test_cli_first_hit_gate_distinguishes_order_at_equal_recall(tmp_path, monkeypatch):
    import json
    import sys
    from unittest.mock import AsyncMock

    from evals.travel_knowledge import run
    from src.infrastructure.config import settings
    from src.infrastructure.knowledge import retrieval

    order = ['noise', 'expected']
    retriever = AsyncMock()
    retriever.last_retrieval_stats = {}

    async def retrieve(*args, **kwargs):
        return [{'source_id': identifier, 'retrieval_mode': 'hybrid'} for identifier in order]

    retriever.retrieve.side_effect = retrieve
    monkeypatch.setattr(settings, 'knowledge_enabled', False)
    monkeypatch.setattr(retrieval, 'get_knowledge_retriever', lambda: retriever)
    monkeypatch.setattr(run, 'capture_index_manifest', AsyncMock(return_value={'status': 'captured'}))
    cases, output = tmp_path / 'cases.json', tmp_path / 'report.json'
    cases.write_text(json.dumps({'cases': [{'case_id': 'ranking', 'kind': 'retrieval', 'split': 'dev',
                                           'query': '规则', 'expected_source_ids': ['expected']}]}))
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'retrieval', '--cases-file', str(cases),
                                    '--output', str(output), '--min-hit-at-1', '0.8'])
    with pytest.raises(SystemExit) as result:
        run.main()
    assert result.value.code == 2
    report = json.loads(output.read_text())
    metrics = report['summary']['hybrid']
    assert metrics['hit_at_1'] == 0.0 and metrics['hit_at_5'] == metrics['recall_at_5'] == 1.0
    assert report['gate']['status'] == 'failed' and 'hybrid.hit_at_1' in report['gate']['failures'][0]

    order.reverse()
    run.main()
    report = json.loads(output.read_text())
    assert report['summary']['hybrid']['hit_at_1'] == 1.0
    assert report['gate']['status'] == 'passed'


def test_missing_baseline_fails_before_provider_execution(tmp_path, monkeypatch):
    import sys
    from unittest.mock import AsyncMock
    from uuid import uuid4

    from evals.travel_knowledge import runner
    from evals.travel_knowledge.run import main
    from src.infrastructure.config import settings

    monkeypatch.setattr(settings, 'knowledge_eval_report_dir', str(tmp_path))
    call = AsyncMock()
    monkeypatch.setattr(runner, 'run_retrieval_case', call)
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'retrieval', '--publish', '--baseline', str(uuid4())])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 2
    call.assert_not_awaited()


@pytest.mark.parametrize('arguments', [
    ['--mode', 'model', '--min-hit-at-5', '0.8'],
    ['--mode', 'retrieval', '--max-recall-drop', '0.05'],
])
def test_incompatible_gate_arguments_fail_before_provider_execution(tmp_path, monkeypatch, arguments):
    import sys
    from unittest.mock import AsyncMock

    from evals.travel_knowledge import runner
    from evals.travel_knowledge.run import main

    retrieval, planning = AsyncMock(), AsyncMock()
    monkeypatch.setattr(runner, 'run_retrieval_case', retrieval)
    monkeypatch.setattr(runner, 'run_suite', planning)
    monkeypatch.setattr(sys, 'argv', ['eval', '--output', str(tmp_path / 'report.json'), *arguments])
    with pytest.raises(SystemExit) as result:
        main()
    assert result.value.code == 2
    retrieval.assert_not_awaited()
    planning.assert_not_awaited()


def test_case_set_loader_rejects_duplicate_identities(tmp_path):
    import json

    from evals.travel_knowledge.run import load_case_set

    case = {'case_id': 'one', 'query': '问题', 'kind': 'retrieval', 'split': 'dev', 'expected_source_ids': []}
    path = tmp_path / 'cases.json'
    path.write_text(json.dumps({'cases': [case, case]}))
    with pytest.raises(ValueError, match='case set'):
        load_case_set(path)


def test_explicit_case_file_is_reported_and_frozen(tmp_path, monkeypatch):
    import json
    import sys

    from evals.travel_knowledge.run import main
    from src.infrastructure.config import settings

    case_file, output = tmp_path / 'cases.json', tmp_path / 'report.json'
    case_file.write_text(json.dumps({'version': 'revised-dev', 'annotation_status': 'pending_human',
        'cases': [{'case_id': 'one', 'query': '问题', 'kind': 'retrieval', 'split': 'dev', 'expected_source_ids': []}]}))
    monkeypatch.setattr(settings, 'knowledge_enabled', False)
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'retrieval', '--cases-file', str(case_file), '--output', str(output)])
    main()
    report = json.loads(output.read_text())
    assert len(report['cases']) == 1
    assert report['case_set_version'] == 'revised-dev'
    assert report['annotation_status'] == 'pending_human'
    assert report['case_file_sha256']
