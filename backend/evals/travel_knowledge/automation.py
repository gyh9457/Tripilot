"""Report provenance and opt-in CI gates, separate from human semantic judgments."""

import hashlib
import json
from datetime import UTC, datetime
from math import isfinite
from uuid import UUID

from src.application.use_cases.knowledge_evaluation_use_cases import retrieval_strategy_complete


def resolve_actor(requested: UUID | None, configured: str) -> UUID:
    if requested is not None:
        return requested
    values = {UUID(value.strip()) for value in configured.split(',') if value.strip()}
    if len(values) != 1:
        raise ValueError('Live evaluation requires --actor-user-id or exactly one configured evaluation admin')
    return values.pop()


async def validate_actor(actor: UUID) -> None:
    from src.infrastructure.persistence.database import bounded_session, get_session_factory
    from src.infrastructure.persistence.models import UserModel

    async with bounded_session(get_session_factory()) as session:
        user = await session.get(UserModel, actor)
        if user is None or not user.is_active:
            raise ValueError('The evaluation actor does not exist or is inactive')


async def execute_as_actor(execute, actor: UUID | None):
    from src.application.model_actor import model_actor

    if actor is not None:
        await validate_actor(actor)
    with model_actor(actor):
        return await execute()


def enrich_report(report: dict, cases, *, configuration, split) -> dict:
    from evals.prompt_tracking import new_tracking
    report.setdefault('prompt_tracking', new_tracking(report.get('mode', 'captured')))
    by_id = {case['case_id']: case for case in cases}
    for row in report.get('cases', []):
        case = by_id.get(row['case_id'], {})
        for name in ('query', 'kind', 'split', 'expected_source_ids', 'expected_behavior', 'answerability', 'execution_fixture', 'citation_scope_expectations'):
            if name in case:
                row[name] = case[name]
    report.update(schema_version=1, split=split, configuration=configuration,
                  case_digest=hashlib.sha256(json.dumps(cases, sort_keys=True).encode()).hexdigest(),
                  corpus_file_digest=configuration.get('corpus_file_digest'),
                  semantic_review_status='pending_human_review')
    report.setdefault('completed_at', datetime.now(UTC).isoformat())
    return report


def check_gate(report, *, min_hit_at_1=None, min_hit=None, min_recall=None, max_recall_drop=None, require_complete=False):
    failures = []
    quality_gate = any(value is not None for value in (min_hit_at_1, min_hit, min_recall, max_recall_drop))
    rows = report.get('cases', [])
    if quality_gate or require_complete:
        if not rows:
            failures.append('No cases executed')
        if any(row.get('status', row.get('outcome')) in {'not_run', 'execution_error'} for row in rows):
            failures.append('Some cases were not run or failed to execute')
        if any(row.get('outcome') == 'preflight_expectation_failed' for row in rows):
            failures.append('Some preflight cases failed their expected clarification checks')
        if report.get('mode') == 'retrieval' and any(
                row.get('status') != 'scored' or not retrieval_strategy_complete(row) for row in rows):
            failures.append('Some requested retrieval strategies are incomplete, degraded, or unverified')
    if quality_gate:
        if report.get('index_manifest_stable') is False:
            failures.append('Database index changed during evaluation')
        summary = report.get('summary') or {}
        if report.get('mode') != 'retrieval' or not summary:
            failures.append('Retrieval quality metrics are unavailable')
        for strategy, metrics in summary.items():
            for name, threshold in (('hit_at_1', min_hit_at_1), ('hit_at_5', min_hit), ('recall_at_5', min_recall)):
                if threshold is None:
                    continue
                value = metrics.get(name)
                if not isinstance(value, (int, float)) or not isfinite(value) or value < threshold:
                    failures.append(f'{strategy}.{name} is unavailable or below {threshold}')
    if max_recall_drop is not None:
        comparison = report.get('comparison') or {}
        metrics = [item for item in comparison.get('metrics', []) if item['metric'] == 'recall_at_5']
        if not comparison.get('comparable') or not metrics:
            failures.append('A comparable baseline is required for recall regression gate')
        for item in metrics:
            delta = item.get('delta')
            if not isinstance(delta, (int, float)) or not isfinite(delta) or delta < -max_recall_drop:
                failures.append(f"{item['strategy']}.recall_at_5 declined or is unavailable")
    return failures


async def capture_index_manifest():
    from src.infrastructure.knowledge.retrieval import get_knowledge_retriever

    retriever = get_knowledge_retriever()
    if retriever is None:
        return {'status': 'disabled'}
    try:
        return await retriever.describe_index()
    except Exception as exc:  # noqa: BLE001 - Artifacts never include raw configuration or SQL errors.
        return {'status': 'unavailable', 'error_type': type(exc).__name__}
