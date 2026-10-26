from copy import deepcopy

from src.application.use_cases.knowledge_evaluation_use_cases import compare_reports


def test_comparison_requires_matching_metadata_and_measured_metrics():
    baseline = {'configuration': {'embedding_model': 'm1'}, 'case_digest': 'a',
                'corpus_file_digest': 'b', 'mode': 'retrieval', 'split': 'dev',
                'index_manifest_stable': True, 'index_manifest': {'status': 'captured'},
                'knowledge_mode': 'enabled', 'strategy': 'all',
                'cases': [{'case_id': 'one', 'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
                           'hit_at_k': 0.5, 'recall_at_k': None, 'mrr': None}],
                'summary': {'hybrid': {'hit_at_5': 0.5, 'recall_at_5': None}}}
    current = deepcopy(baseline)
    current['summary']['hybrid']['hit_at_5'] = 0.75
    comparison = compare_reports(current, baseline)
    assert comparison['comparable'] is True
    assert comparison['metrics'] == [{'strategy': 'hybrid', 'metric': 'hit_at_5',
                                      'current': 0.75, 'baseline': 0.5, 'delta': 0.25}]
    current['configuration']['embedding_model'] = 'm2'
    assert compare_reports(current, baseline)['comparable'] is False
    assert compare_reports({}, {})['comparable'] is False


def test_unmeasured_or_invalid_values_are_not_comparable():
    base = {'configuration': {'model': 'm'}, 'case_digest': 'a',
            'corpus_file_digest': 'b', 'mode': 'retrieval', 'split': 'dev',
                'index_manifest_stable': True, 'index_manifest': {'status': 'captured'},
            'summary': {'hybrid': {'scored': 0, 'not_run': 40, 'hit_at_5': None}}}
    assert compare_reports(base, base)['comparable'] is False
    for invalid in (True, float('nan'), float('inf')):
        base['summary']['hybrid']['hit_at_5'] = invalid
        assert compare_reports(base, base)['comparable'] is False
    base['summary']['hybrid']['hit_at_5'] = 0.5
    base['configuration'] = {}
    assert compare_reports(base, base)['comparable'] is False


def test_partial_runs_or_different_sample_coverage_cannot_compare():
    base = {'configuration': {'model': 'm'}, 'case_digest': 'a',
            'corpus_file_digest': 'b', 'mode': 'retrieval', 'split': 'dev',
                'index_manifest_stable': True, 'index_manifest': {'status': 'captured'},
            'summary': {'hybrid': {'hit_at_5': 1.0}},
            'cases': [{'case_id': 'one', 'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
                       'hit_at_k': 1.0, 'recall_at_k': 1.0, 'mrr': 1.0}]}
    assert compare_reports(base, base)['comparable'] is True
    for mutation in ('missing', 'not_run', 'execution_error', 'different_id', 'duplicate', 'missing_metric'):
        other = deepcopy(base)
        if mutation == 'missing':
            other.pop('cases')
        elif mutation in ('not_run', 'execution_error'):
            other['cases'][0]['status'] = mutation
        elif mutation == 'different_id':
            other['cases'][0]['case_id'] = 'two'
        elif mutation == 'duplicate':
            other['cases'].append(deepcopy(other['cases'][0]))
        else:
            other['cases'][0]['hit_at_k'] = None
        assert compare_reports(base, other)['comparable'] is False, mutation


def test_index_capture_and_stability_are_required():
    base = {'configuration': {'model': 'm'}, 'case_digest': 'a',
            'corpus_file_digest': 'b', 'mode': 'retrieval', 'split': 'dev',
            'index_manifest_stable': True, 'index_manifest': {'status': 'captured'},
            'summary': {'hybrid': {'hit_at_5': 1.0}},
            'cases': [{'case_id': 'one', 'strategy': 'hybrid', 'status': 'scored', 'actual_modes': ['hybrid'],
                       'hit_at_k': 1.0, 'recall_at_k': 1.0, 'mrr': 1.0}]}
    assert compare_reports(base, base)['comparable'] is True
    for field, value in (('index_manifest_stable', False),
                         ('index_manifest_stable', None),
                         ('index_manifest', {'status': 'unavailable'}),
                         ('index_manifest', None)):
        other = deepcopy(base)
        other[field] = value
        assert compare_reports(base, other)['comparable'] is False
