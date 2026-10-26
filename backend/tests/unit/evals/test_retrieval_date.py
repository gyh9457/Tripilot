import json
import sys
from copy import deepcopy
from datetime import date

import pytest


@pytest.fixture
def dated_retriever(monkeypatch):
    from src.infrastructure.knowledge import retrieval

    class DatedRetriever:
        async def retrieve(self, destination, names, query, visit_date=None, strategy='hybrid'):
            assert visit_date is not None
            return [{'source_id': f'window-{visit_date.isoformat()}', 'retrieval_mode': strategy}]

    monkeypatch.setattr(retrieval, 'get_knowledge_retriever', DatedRetriever)


@pytest.mark.asyncio
@pytest.mark.parametrize('selected_date', [None, date(2026, 10, 23)])
async def test_comparison_scores_selected_window_and_records_same_date(dated_retriever, selected_date):
    from evals.travel_knowledge.runner import compare_retrieval

    expected_date = '2026-10-20' if selected_date is None else '2026-10-23'
    kwargs = {} if selected_date is None else {'retrieval_date': selected_date}
    rows = await compare_retrieval(
        {'case_id': 'synthetic', 'query': 'window', 'expected_source_ids': [f'window-{expected_date}']},
        **kwargs,
    )
    assert [row['strategy'] for row in rows] == ['keyword', 'vector', 'hybrid']
    assert [row['hit_at_k'] for row in rows] == [1.0, 1.0, 1.0]
    assert all(row['configuration']['visit_date_for_retrieval'] == expected_date for row in rows)


@pytest.mark.parametrize('strategy', ['keyword', 'vector', 'hybrid', 'compare'])
@pytest.mark.parametrize('selected_date', [None, '2026-10-23'])
def test_cli_date_matches_scored_rows_progress_and_final_report(
    monkeypatch, tmp_path, dated_retriever, strategy, selected_date,
):
    from evals.travel_knowledge import run
    from src.infrastructure.config import settings

    monkeypatch.setattr(settings, 'knowledge_enabled', False)

    async def manifest():
        return {'status': 'captured', 'synthetic': True}

    monkeypatch.setattr(run, 'capture_index_manifest', manifest)
    expected_date = selected_date or '2026-10-20'
    cases = tmp_path / 'cases.json'
    cases.write_text(json.dumps({'cases': [{
        'case_id': 'synthetic', 'kind': 'retrieval', 'split': 'dev', 'query': 'window',
        'expected_source_ids': [f'window-{expected_date}'],
    }]}))
    output = tmp_path / 'report.json'
    writes = []
    original_write = run.write_json

    def record_write(path, report):
        writes.append(deepcopy(report))
        original_write(path, report)

    monkeypatch.setattr(run, 'write_json', record_write)
    argv = ['eval', '--mode', 'retrieval', '--strategy', strategy, '--cases-file', str(cases),
            '--output', str(output)]
    if selected_date:
        argv += ['--retrieval-date', selected_date]
    monkeypatch.setattr(sys, 'argv', argv)
    run.main()
    final = json.loads(output.read_text())
    progress = json.loads(output.with_suffix('.progress.json').read_text())
    expected_strategies = ['keyword', 'vector', 'hybrid'] if strategy == 'compare' else [strategy]
    assert [row['strategy'] for row in final['cases']] == expected_strategies
    assert len(writes) == len(expected_strategies) + 1
    assert progress['completed_at'] is None
    for report in writes:
        assert report['configuration']['visit_date_for_retrieval'] == expected_date
        assert all(row['configuration']['visit_date_for_retrieval'] == expected_date
                   and row['retrieved_source_ids'] == [f'window-{expected_date}']
                   and row['hit_at_k'] == 1.0 for row in report['cases'])
    assert all(final['summary'][key]['hit_at_5'] == 1.0 for key in expected_strategies)


@pytest.mark.parametrize('invalid', ['2026-02-30', '20261023', '2026-W43-5', '2026-1-2',
                                     '2026-10-23T00:00:00', ' 2026-10-23', ''])
def test_invalid_retrieval_date_is_rejected_before_loading_or_execution(monkeypatch, tmp_path, capsys, invalid):
    from evals.travel_knowledge import run

    def no_case_load(path):
        pytest.fail('Invalid retrieval date reached case loading')

    monkeypatch.setattr(run, 'load_case_set', no_case_load)
    output = tmp_path / 'report.json'
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', 'retrieval', '--retrieval-date', invalid,
                                    '--output', str(output)])
    with pytest.raises(SystemExit) as exc:
        run.main()
    assert exc.value.code == 2
    assert 'Expected an ISO date (YYYY-MM-DD)' in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize('mode', ['contract', 'model'])
def test_cli_suite_date_metadata_does_not_replace_planning_fixture(monkeypatch, tmp_path, mode):
    from evals.travel_knowledge import automation, run
    from src.infrastructure.config import settings
    from src.infrastructure.llm import graph
    from src.infrastructure.llm.schemas import TripPlan

    monkeypatch.setattr(settings, 'knowledge_enabled', False)
    monkeypatch.setattr(run, 'resolve_actor', lambda *args: None)

    async def manifest():
        return {'status': 'captured', 'synthetic': True}

    monkeypatch.setattr(automation, 'capture_index_manifest', manifest)

    async def plan(trip, context):
        assert trip.date_range.start_date == date(2027, 1, 12)
        assert trip.date_range.end_date == date(2027, 1, 13)
        return TripPlan.model_validate({'days': [{'date': '2027-01-12', 'items': []}]}), None

    monkeypatch.setattr(graph, 'plan_itinerary', plan)
    fixture = {'date': '2027-01-12', 'end_date': '2027-01-13',
               'start_time': '09:00', 'end_time': '10:00'}
    cases = tmp_path / 'cases.json'
    cases.write_text(json.dumps({'cases': [{
        'case_id': 'synthetic', 'kind': 'planning', 'split': 'dev', 'query': 'fixture',
        'expected_source_ids': [], 'execution_fixture': fixture,
    }]}))
    output = tmp_path / 'report.json'
    monkeypatch.setattr(sys, 'argv', ['eval', '--mode', mode, '--knowledge', 'compare',
                                    '--retrieval-date', '2026-10-23', '--cases-file', str(cases),
                                    '--output', str(output)])
    run.main()
    final = json.loads(output.read_text())
    progress = json.loads(output.with_suffix('.progress.json').read_text())
    for report in (final, progress):
        assert report['configuration']['visit_date_for_retrieval'] == '2026-10-23'
        assert len(report['cases']) == 2
        assert all(row['outcome'] == 'plan_returned' and row['declared_inputs'] == fixture
                   and row['plan']['days'][0]['date'] == '2027-01-12' for row in report['cases'])
