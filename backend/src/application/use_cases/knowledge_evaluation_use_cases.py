from math import isfinite

from src.domain.interfaces.knowledge_evaluation_repository import KnowledgeEvaluationRepository


def _valid_number(value) -> bool:
    return type(value) in (int, float) and isfinite(value)


def retrieval_strategy_complete(row: dict) -> bool:
    """Require recorded execution modes, including for legacy reports and empty results."""
    strategy, modes = row.get('strategy'), row.get('actual_modes')
    return (strategy in {'keyword', 'vector', 'hybrid'}
            and isinstance(modes, list) and bool(modes)
            and all(mode == strategy for mode in modes)
            and row.get('strategy_complete') is not False)


def _comparison_coverage(report: dict, warnings: list[str], label: str) -> dict:
    rows = report.get('cases')
    if not isinstance(rows, list) or not rows:
        warnings.append(f'{label}: missing evaluation cases')
        return {}
    coverage = {}
    for row in rows:
        strategy, case_id = row.get('strategy'), row.get('case_id')
        if not strategy or not case_id:
            warnings.append(f'{label}: case lacks strategy or identity')
            continue
        group = coverage.setdefault(strategy, {'cases': set(), 'metrics': {
            metric: set() for metric in ('hit_at_1', 'hit_at_k', 'recall_at_k', 'mrr')}})
        if case_id in group['cases']:
            warnings.append(f'{label}: duplicate case {strategy}/{case_id}')
        group['cases'].add(case_id)
        if row.get('status') != 'scored':
            warnings.append(f'{label}: unscored case {strategy}/{case_id}')
        if report.get('mode') == 'retrieval' and not retrieval_strategy_complete(row):
            warnings.append(f'{label}: requested strategy execution is incomplete or unverified: {strategy}/{case_id}')
        for metric, identities in group['metrics'].items():
            if row.get('status') == 'scored' and _valid_number(row.get(metric)):
                identities.add(case_id)
    return coverage

def compare_reports(current: dict, baseline: dict) -> dict:
    warnings = []
    required = ['configuration', 'case_digest', 'corpus_file_digest', 'mode', 'split']
    if current.get('mode') != 'retrieval' or baseline.get('mode') != 'retrieval':
        required.append('knowledge_mode')
    if current.get('mode') == 'captured' or baseline.get('mode') == 'captured':
        required.append('prediction_provenance')
    for field in required:
        if not current.get(field) or not baseline.get(field):
            warnings.append(f'Missing comparison metadata: {field}')
        elif current[field] != baseline[field]:
            warnings.append(f'Comparison metadata differs: {field}')
    for label, report in (('Current', current), ('Baseline', baseline)):
        if report.get('mode') == 'retrieval':
            if report.get('index_manifest_stable') is not True:
                warnings.append(f'{label}: index manifest is missing or changed during evaluation')
            manifest = report.get('index_manifest')
            if not isinstance(manifest, dict) or manifest.get('status') != 'captured':
                warnings.append(f'{label}: active database index manifest was not captured')
    current_coverage = _comparison_coverage(current, warnings, 'Current')
    baseline_coverage = _comparison_coverage(baseline, warnings, 'Baseline')
    if current_coverage != baseline_coverage:
        warnings.append('Per-strategy case identities or valid metric coverage differs')
    current_summary = current.get('summary', {})
    baseline_summary = baseline.get('summary', {})
    metrics = []
    has_quality = False
    if set(current_summary) != set(baseline_summary):
        warnings.append('Retrieval strategy sets differ')
    if set(current_coverage) != set(current_summary) or set(baseline_coverage) != set(baseline_summary):
        warnings.append('Summary strategy set does not match evaluated cases')
    for strategy in sorted(current_summary.keys() & baseline_summary.keys()):
        left, right = current_summary[strategy], baseline_summary[strategy]
        if not isinstance(left, dict) or not isinstance(right, dict):
            continue
        for metric in sorted(left.keys() & right.keys()):
            a, b = left[metric], right[metric]
            if _valid_number(a) and _valid_number(b):
                row_metric = {'hit_at_1': 'hit_at_1', 'hit_at_5': 'hit_at_k', 'recall_at_5': 'recall_at_k',
                              'mrr_at_5': 'mrr'}.get(metric)
                if row_metric and current_coverage.get(strategy, {}).get('metrics', {}).get(row_metric):
                    has_quality = True
                elif row_metric:
                    warnings.append(f'No measured cases support summary {strategy}/{metric}')
                metrics.append({'strategy': strategy, 'metric': metric, 'current': a,
                                'baseline': b, 'delta': a - b})
    if current.get('strategy') != baseline.get('strategy'):
        warnings.append('Retrieval strategy selection differs; only shared strategies compared')
    if not has_quality:
        warnings.append('No shared measured retrieval-quality metrics')
    return {'comparable': not warnings, 'warnings': warnings, 'metrics': metrics}


class KnowledgeEvaluationUseCases:
    def __init__(self, repository: KnowledgeEvaluationRepository):
        self.repository = repository

    def list_runs(self) -> list[dict]:
        return self.repository.list_runs()

    def get_run(self, run_id: str) -> dict:
        return self.repository.get_run(run_id)

    def compare(self, run_id: str, baseline_id: str) -> dict:
        return compare_reports(self.get_run(run_id)['report'],
                               self.get_run(baseline_id)['report'])

    def save_review(self, run_id: str, row_index: int, reviewer_id: str,
                    judgments: dict, notes: str) -> dict:
        return self.repository.save_review(run_id, row_index, reviewer_id, judgments, notes)
