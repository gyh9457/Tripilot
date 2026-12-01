"""Score captured retrieval outputs; never fabricate predictions or semantic reviews."""

import argparse
import asyncio
import hashlib
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

from .audit import redact_values, write_json, write_review_packet
from .automation import (
    capture_index_manifest,
    check_gate,
    enrich_report,
    execute_as_actor,
    resolve_actor,
)
from .runner import DEFAULT_RETRIEVAL_DATE
from .scoring import citation_metrics, retrieval_metrics, semantic_metrics, summarize_retrieval


def load_case_set(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        cases = data['cases']
        if not isinstance(cases, list) or not cases:
            raise ValueError
        identities = set()
        for case in cases:
            if (not isinstance(case.get('case_id'), str) or not case['case_id']
                    or case['case_id'] in identities
                    or case.get('split') not in {'dev', 'holdout'}
                    or case.get('kind') not in {'retrieval', 'planning'}
                    or not isinstance(case.get('query'), str) or not case['query'].strip()
                    or not isinstance(case.get('expected_source_ids'), list)
                    or not all(isinstance(value, str) for value in case['expected_source_ids'])):
                raise ValueError
            if case['kind'] == 'planning':
                from datetime import date
                fixture = case['execution_fixture']
                if 'preflight_expected_reply' in fixture:
                    fragments = fixture['preflight_expected_reply']
                    if (fixture.get('scenario') not in {'initial', 'full_revision'}
                            or not isinstance(fragments, list) or not fragments or not case['expected_source_ids']
                            or not all(isinstance(text, str) and text.strip() for text in fragments)):
                        raise ValueError
                date.fromisoformat(fixture['date'])
                if not all(isinstance(fixture.get(key), str) for key in ('start_time', 'end_time')):
                    raise ValueError
                if data.get('fixture_contract') == 'explicit-v1':
                    if fixture.get('scenario') not in {'initial', 'full_revision', 'partial_revision', 'explanation'}:
                        raise ValueError
                    if date.fromisoformat(fixture['end_date']) < date.fromisoformat(fixture['date']):
                        raise ValueError
                    if not all(isinstance(fixture.get(key), list) for key in ('constraints', 'travelers', 'must_visit')):
                        raise ValueError
                    if not isinstance(fixture.get('name'), str):
                        raise ValueError
            identities.add(case['case_id'])
        return data
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise ValueError('Invalid evaluation case set') from None


def evaluate(cases: list[dict], predictions: dict) -> dict:
    rows = []
    for case in cases:
        prediction = predictions.get(case["case_id"])
        row = {
            "case_id": case["case_id"],
            "status": "scored" if prediction else "not_run",
            **semantic_metrics(None),
        }
        if prediction:
            row.update(
                retrieval_metrics(
                    prediction.get("retrieved_source_ids", []), case["expected_source_ids"]
                )
            )
            row.update(
                citation_metrics(
                    prediction.get("cited_evidence_ids", []),
                    prediction.get("evidence_sources", {}),
                    case["expected_source_ids"],
                )
            )
        rows.append(row)
    return {"semantic_review_status": "pending_human_review", "cases": rows}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    def iso_date(value):
        try:
            parsed = date.fromisoformat(value)
            if parsed.isoformat() == value:
                return parsed
        except ValueError:
            pass
        raise argparse.ArgumentTypeError('Expected an ISO date (YYYY-MM-DD)')

    parser.add_argument('--retrieval-date', type=iso_date, default=DEFAULT_RETRIEVAL_DATE,
                        help='Retrieval probe visit date in YYYY-MM-DD (default: 2026-10-20); planning uses fixture dates')
    parser.add_argument("--predictions", type=Path)
    parser.add_argument('--cases-file', type=Path, default=Path(__file__).with_name('cases.json'))
    parser.add_argument(
        "--mode", choices=["captured", "contract", "model", "retrieval"], default="captured"
    )
    parser.add_argument("--split", choices=["dev", "holdout", "all"], default="dev")
    parser.add_argument("--output", type=Path)
    parser.add_argument('--progress-output', type=Path, help='Atomic partial report after each case; defaults to OUTPUT.progress.json')
    parser.add_argument('--review-packet', type=Path, help='Write pending human review JSON and Markdown at this prefix')
    parser.add_argument('--review-report', type=Path, help='Build review packet from an existing report without execution')
    parser.add_argument("--publish", action="store_true", help="Archive the run for the internal console")
    parser.add_argument("--env-file", type=Path, help="Explicit local service configuration; never copied to reports")
    parser.add_argument("--baseline", type=UUID, help="Previously published report UUID")
    parser.add_argument("--require-complete", action="store_true")
    parser.add_argument('--actor-user-id', type=UUID, help='Active user charged by existing model quotas for live evaluation')
    parser.add_argument('--map-mode', choices=['fixed_unavailable', 'live'], default='fixed_unavailable',
                        help='Keep planning map conditions fixed, or explicitly enable live MCP')
    def ratio(value):
        number = float(value)
        if not 0 <= number <= 1:
            raise argparse.ArgumentTypeError('Expected a finite ratio between 0 and 1')
        return number
    parser.add_argument("--min-hit-at-1", type=ratio)
    parser.add_argument("--min-hit-at-5", type=ratio)
    parser.add_argument("--min-recall-at-5", type=ratio)
    parser.add_argument("--max-recall-drop", type=ratio)
    parser.add_argument(
        "--strategy", choices=["keyword", "vector", "hybrid", "compare"], default="hybrid"
    )
    parser.add_argument(
        "--knowledge", choices=["enabled", "disabled", "compare"], default="enabled"
    )
    args = parser.parse_args()
    if args.review_report:
        if not args.review_packet:
            parser.error('--review-report requires --review-packet')
        write_review_packet(json.loads(args.review_report.read_text()), args.review_packet)
        return
    if not args.output and not args.publish:
        parser.error('Provide --output or --publish')
    thresholds = dict(min_hit_at_1=args.min_hit_at_1, min_hit=args.min_hit_at_5,
                      min_recall=args.min_recall_at_5, max_recall_drop=args.max_recall_drop)
    quality_gate = any(value is not None for value in thresholds.values())
    if quality_gate and args.mode != 'retrieval':
        parser.error('Retrieval quality gates require --mode retrieval')
    if args.max_recall_drop is not None and args.baseline is None:
        parser.error('--max-recall-drop requires --baseline')
    if args.map_mode == 'live' and args.mode != 'model':
        parser.error('--map-mode live requires --mode model')
    try:
        case_set = load_case_set(args.cases_file)
    except ValueError as exc:
        parser.error(str(exc))
    if args.env_file:
        if not args.env_file.is_file():
            parser.error('The configuration file does not exist')
        from dotenv import load_dotenv
        load_dotenv(args.env_file, override=False)
    from src.infrastructure.config import settings
    cases = case_set['cases']
    selected = [case for case in cases if args.split == "all" or case["split"] == args.split]
    live_preflight = settings.knowledge_enabled and args.knowledge != 'disabled' and any(
        case['kind'] == 'planning' and 'preflight_expected_reply' in case['execution_fixture'] for case in selected
    )
    needs_actor = ((args.mode == 'retrieval' and settings.knowledge_enabled)
                   or (args.mode == 'model' and (live_preflight
                       or (settings.llm_api_key and settings.llm_base_url and settings.llm_model))))
    actor = None
    if needs_actor:
        try:
            actor = resolve_actor(args.actor_user_id, settings.knowledge_eval_admin_user_ids)
        except ValueError as exc:
            parser.error(str(exc))

    def execute(factory):
        try:
            return asyncio.run(execute_as_actor(factory, actor))
        except ValueError as exc:
            parser.error(str(exc))
        except Exception as exc:  # noqa: BLE001 - Setup errors must not expose DSNs or credentials.
            parser.error(f'Evaluation setup failed: {type(exc).__name__}')
    repository = None
    baseline = None
    if args.baseline or args.publish:
        from src.infrastructure.config import settings
        from src.infrastructure.evaluations.repository import FileKnowledgeEvaluationRepository
        repository = FileKnowledgeEvaluationRepository(settings.knowledge_eval_report_dir)
        if args.baseline:
            try:
                baseline = repository.get_run(str(args.baseline))
            except (FileNotFoundError, KeyError):
                parser.error('Baseline report was not found')
    started_at = datetime.now(UTC).isoformat()
    progress_path = args.progress_output or (args.output.with_suffix('.progress.json') if args.output else None)

    def checkpoint(partial):
        partial = enrich_report(partial, selected, configuration=partial.get('configuration', {}), split=args.split)
        partial['completed_at'] = None
        partial.update(case_set_version=case_set.get('version'),
                       case_file_sha256=hashlib.sha256(args.cases_file.read_bytes()).hexdigest())
        if progress_path:
            write_json(progress_path, partial)
        # Only counts/status leave the report store; never emit held questions or errors.
        progress = partial.get('progress', {})
        print(json.dumps({'event': 'evaluation_progress', 'completed': progress.get('completed'),
                          'expected': progress.get('expected')}, ensure_ascii=False), file=sys.stderr)

    if args.mode == "captured":
        if args.predictions is None:
            parser.error("--predictions is required for captured mode")
        report = evaluate(selected, json.loads(args.predictions.read_text()))
    elif args.mode == "retrieval":
        from .runner import run_retrieval_case

        async def run_retrieval():
            manifest = await capture_index_manifest()
            rows = []
            from .runner import evaluation_metadata
            config = evaluation_metadata(retrieval_date=args.retrieval_date)
            expected = sum(c['kind'] == 'retrieval' for c in selected) * (3 if args.strategy == 'compare' else 1)
            for case in selected:
                if case["kind"] == "retrieval":
                    if args.strategy == "compare":
                        for strategy in ('keyword', 'vector', 'hybrid'):
                            rows.append(await run_retrieval_case(case, strategy=strategy, retrieval_date=args.retrieval_date))
                            checkpoint({'mode': 'retrieval', 'started_at': started_at, 'completed_at': None,
                                'configuration': config, 'index_manifest': manifest, 'cases': rows,
                                'progress': {'completed': len(rows), 'expected': expected}})
                    else:
                        rows.append(await run_retrieval_case(case, strategy=args.strategy, retrieval_date=args.retrieval_date))
                        checkpoint({'mode': 'retrieval', 'started_at': started_at, 'completed_at': None,
                            'configuration': config, 'index_manifest': manifest, 'cases': rows,
                            'progress': {'completed': len(rows), 'expected': expected}})
            return rows, manifest, await capture_index_manifest()

        rows, manifest, after = execute(run_retrieval)
        report = {"mode": "retrieval", "cases": rows, "summary": summarize_retrieval(rows),
                  'index_manifest': manifest, 'index_manifest_after': after,
                  'index_manifest_stable': manifest == after and manifest.get('status') == 'captured'}
    else:
        from .runner import run_suite

        report = execute(lambda: run_suite(selected, mode=args.mode, knowledge_mode=args.knowledge, map_mode=args.map_mode, checkpoint=checkpoint, retrieval_date=args.retrieval_date))
    from .runner import evaluation_metadata
    report = enrich_report(report, selected, configuration=evaluation_metadata(retrieval_date=args.retrieval_date), split=args.split)
    report.update(case_set_version=case_set.get('version'), annotation_status=case_set.get('annotation_status'),
                  case_file_sha256=hashlib.sha256(args.cases_file.read_bytes()).hexdigest())
    report['actor_user_id'] = str(actor) if actor else None
    if args.mode in {'model', 'contract'}:
        report['configuration']['map_mode'] = report['map_mode']
    if args.mode in {'retrieval', 'model'} and 'index_manifest' in report:
        report['configuration']['index_manifest'] = report['index_manifest']
    report.setdefault('mode', args.mode)
    report['strategy'] = args.strategy if args.mode == 'retrieval' else None
    if args.mode == 'captured':
        report['prediction_provenance'] = {'kind': 'captured',
            'file_digest': hashlib.sha256(args.predictions.read_bytes()).hexdigest()}
    if baseline is not None:
        from src.application.use_cases.knowledge_evaluation_use_cases import compare_reports
        report['baseline_id'] = str(args.baseline)
        report['comparison'] = compare_reports(report, baseline['report'])
    failures = check_gate(report, **thresholds, require_complete=args.require_complete)
    gate_enabled = args.require_complete or quality_gate
    report['gate'] = {'status': ('failed' if failures else 'passed') if gate_enabled else 'not_requested',
                      'failures': failures}
    report = redact_values(report)
    if args.output:
        write_json(args.output, report)
    if args.review_packet:
        write_review_packet(report, args.review_packet)
    if args.publish:
        assert repository is not None
        published = repository.publish(report)
        print(json.dumps({'run_id': published['id'], 'gate': report['gate']}, ensure_ascii=False))
    if failures:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
