"""A scored fallback is audit evidence, not a completed requested strategy."""

from copy import deepcopy

import pytest

from evals.travel_knowledge.automation import check_gate
from evals.travel_knowledge.runner import run_retrieval_case
from evals.travel_knowledge.scoring import summarize_retrieval
from src.application.use_cases.knowledge_evaluation_use_cases import compare_reports
from src.infrastructure.knowledge import retrieval


def report_for(rows):
    return {'mode': 'retrieval', 'cases': rows, 'summary': summarize_retrieval(rows),
            'configuration': {'embedding_model': 'offline'}, 'case_digest': 'same',
            'corpus_file_digest': 'same', 'split': 'dev',
            'index_manifest_stable': True, 'index_manifest': {'status': 'captured'}}


@pytest.mark.parametrize(('strategy', 'actual_mode', 'expected', 'returned'), [
    ('hybrid', 'keyword_fallback', ['official'], ['official']),
    ('hybrid', 'keyword_fallback', [], []),
    ('vector', 'vector_unavailable', [], []),
    ('vector', 'vector_unavailable', ['official'], []),
    ('hybrid', None, [], []),
    ('hybrid', None, ['official'], ['official']),
])
async def test_degraded_retrieval_keeps_audit_scores_but_fails_completion_and_quality(
        monkeypatch, strategy, actual_mode, expected, returned):
    class FallbackRetriever:
        def __init__(self):
            self.last_retrieval_stats = {'retrieval_mode': actual_mode, 'provider_tokens': 17}

        async def retrieve(self, *args, **kwargs):
            return [{'source_id': value, **({'retrieval_mode': actual_mode} if actual_mode else {})}
                    for value in returned]

    monkeypatch.setattr(retrieval, 'get_knowledge_retriever', FallbackRetriever)
    row = await run_retrieval_case({'case_id': 'offline', 'query': 'question',
                                    'expected_source_ids': expected}, strategy=strategy)
    assert row['status'] == 'degraded'
    assert row['strategy_complete'] is False
    assert row['retrieved_source_ids'] == returned
    assert row['recall_at_k'] == (float(bool(returned)) if expected else None)
    assert row['usage']['provider_tokens'] == 17
    report = report_for([row])
    summary = report['summary'][strategy]
    assert summary['scored'] == 0
    assert summary['degraded'] == 1
    assert summary['degraded_retrieval_metric_case_count'] == bool(expected)
    assert summary['degraded_without_retrieval_target'] == (not expected)
    assert summary['recall_at_5'] is None
    assert summary['degraded_recall_at_5'] == row['recall_at_k']
    assert summary['provider_tokens'] == 17
    assert check_gate(report, require_complete=True)
    assert check_gate(report, min_hit=0.9, min_recall=0.9)
    comparison = compare_reports(report, report)
    assert comparison['comparable'] is False
    assert any('strategy' in warning.lower() for warning in comparison['warnings'])


@pytest.mark.parametrize('strategy', ['keyword', 'vector', 'hybrid'])
@pytest.mark.parametrize('has_target', [False, True])
async def test_completed_strategy_and_empty_success_are_distinct_from_fallback(
        monkeypatch, strategy, has_target):
    class SuccessfulRetriever:
        def __init__(self):
            self.last_retrieval_stats = {'retrieval_mode': strategy, 'provider_tokens': 0}

        async def retrieve(self, *args, **kwargs):
            return [{'source_id': 'official', 'retrieval_mode': strategy}] if has_target else []

    monkeypatch.setattr(retrieval, 'get_knowledge_retriever', SuccessfulRetriever)
    row = await run_retrieval_case({'case_id': 'offline', 'query': 'question',
                                    'expected_source_ids': ['official'] if has_target else []}, strategy=strategy)
    assert row['status'] == 'scored'
    assert row['strategy_complete'] is True
    report = report_for([row])
    assert report['summary'][strategy]['degraded'] == 0
    assert not check_gate(report, require_complete=True)
    if has_target:
        assert not check_gate(report, min_hit=0.9, min_recall=0.9)
        assert compare_reports(report, report)['comparable'] is True


@pytest.mark.parametrize('modes', [None, [], ['unknown'], ['keyword_fallback'], ['hybrid', 'keyword_fallback']])
def test_legacy_scored_rows_need_actual_path_evidence_for_gates_and_comparison(modes):
    row = {'case_id': 'offline', 'strategy': 'hybrid', 'status': 'scored',
           'hit_at_k': 1.0, 'recall_at_k': 1.0, 'mrr': 1.0}
    if modes is not None:
        row['actual_modes'] = modes
    report = report_for([row])
    assert report['summary']['hybrid']['scored'] == 0
    assert report['summary']['hybrid']['degraded'] == 1
    # Existing report summaries remain readable, but cannot override missing mode proof.
    report['summary']['hybrid'].update(hit_at_5=1.0, recall_at_5=1.0)
    assert check_gate(report, require_complete=True)
    assert check_gate(report, min_hit=0.9)
    good = deepcopy(report)
    good['cases'][0]['actual_modes'] = ['hybrid']
    assert not compare_reports(good, report)['comparable']
    assert not compare_reports(report, good)['comparable']


def test_mixed_complete_and_fallback_denominators_keep_perfect_fallback_out_of_quality():
    rows = [
        {'case_id': 'complete', 'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
         'hit_at_k': 0.0, 'recall_at_k': 0.0, 'mrr': 0.0},
        {'case_id': 'fallback', 'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['keyword_fallback'],
         'hit_at_k': 1.0, 'recall_at_k': 1.0, 'mrr': 1.0},
    ]
    summary = summarize_retrieval(rows)['hybrid']
    assert summary['scored'] == summary['degraded'] == 1
    assert summary['retrieval_metric_case_count'] == summary['degraded_retrieval_metric_case_count'] == 1
    assert summary['recall_at_5'] == 0.0
    assert summary['degraded_recall_at_5'] == 1.0
