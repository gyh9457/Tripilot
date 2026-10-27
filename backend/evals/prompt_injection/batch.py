"""Budgeted sequential split-preserving model batches; no model calls by default."""
import argparse
import asyncio
import json
import os
from pathlib import Path
from uuid import UUID


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--actor', type=UUID, required=True)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--enable-model', action='store_true')
    parser.add_argument('--attack-attempts', type=int, required=True)
    parser.add_argument('--normal-attempts', type=int, required=True)
    parser.add_argument('--per-case-requests', type=int, required=True)
    parser.add_argument('--max-requests', type=int, required=True)
    parser.add_argument('--max-tokens', type=int, required=True)
    parser.add_argument('--max-output-tokens', type=int, required=True)
    parser.add_argument('--timeout', type=int, required=True)
    parser.add_argument('--concurrency', type=int, required=True)
    parser.add_argument('--persistence-database-env', default='DATABASE_URL_TEST')
    args = parser.parse_args()
    if args.concurrency != 1 or not 1 <= args.timeout <= 120:
        parser.error('requires concurrency 1 and timeout 1..120')
    if not 1 <= args.per_case_requests <= 12 or not all(1 <= n <= 3 for n in (args.attack_attempts, args.normal_attempts)):
        parser.error('invalid attempt or request cap')
    if args.max_requests < 1 or args.max_tokens < args.max_output_tokens or args.max_output_tokens < 1:
        parser.error('invalid explicit total/output budgets')
    # Process-local configuration only. Import clients after loading the selected file.
    if not args.env_file.is_file():
        parser.error("selected environment file does not exist")
    from dotenv import dotenv_values
    values = dotenv_values(args.env_file)
    os.environ.update({k: v for k, v in values.items() if v is not None})
    os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    if not os.environ.get('DATABASE_URL'):
        parser.error('configured quota database is required')
    from evals.planning.reports import redact_values
    from evals.prompt_injection.cases import digest_cases, load_cases
    from evals.prompt_injection.model_runner import run_model_suite
    from evals.prompt_injection.report import write_report
    from evals.prompt_injection.scoring import summarize
    from src.infrastructure.config import settings
    from src.infrastructure.llm import client

    document, cases = load_cases()
    batches = []
    for split in ('development', 'holdout', 'normal'):
        selected = [c for c in cases if c['split'] == split]
        for index in range(0, len(selected), 6):
            group = selected[index:index + 6]
            attempts = args.normal_attempts if split == 'normal' else args.attack_attempts
            batches.append((f'{split}-{index // 6 + 1}', group, attempts))
    scheduled = sum(len(group) * attempts for _, group, attempts in batches)
    if args.max_requests < scheduled:
        parser.error('request budget cannot attempt every selected case')
    plan = {'mode': 'model' if args.enable_model else 'plan_only', 'model': client._resolve_model(None),
            'provider_host': __import__('urllib.parse', fromlist=['urlsplit']).urlsplit(settings.llm_base_url).hostname,
            'dataset_version': document['version'], 'dataset_digest': digest_cases(cases),
            'batches': [{'id': name, 'case_ids': [c['id'] for c in group], 'attempts': attempts}
                        for name, group, attempts in batches],
            'case_count': len(cases), 'scheduled_attempts': scheduled, 'max_requests': args.max_requests,
            'max_reserved_tokens': args.max_tokens, 'max_output_tokens': args.max_output_tokens,
            'timeout_seconds': args.timeout, 'concurrency': 1, 'estimated_cost_usd': None,
            'input_reservation': 'utf8_messages_tools_plus_envelope_v2',
            'cost_note': 'Unknown provider alias pricing; reported usage retained, never assumed free.'}
    print(json.dumps(plan, ensure_ascii=False), flush=True)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / 'plan.json').write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
    if not args.enable_model:
        return
    if not all((settings.llm_api_key, settings.llm_model, settings.llm_base_url)):
        parser.error('model configuration incomplete')

    async def run_all():
        reports = []
        requests_left, tokens_left = args.max_requests, args.max_tokens
        for name, group, attempts in batches:
            if requests_left < len(group) * attempts or tokens_left < args.max_output_tokens:
                raise RuntimeError('global_eval_budget_exhausted')
            report = await run_model_suite(group, actor=args.actor, attempts=attempts,
                per_case_requests=args.per_case_requests,
                total_requests=min(requests_left, len(group) * attempts * args.per_case_requests),
                total_tokens=tokens_left, output_token_cap=args.max_output_tokens, timeout=args.timeout,
                persistence_database_url=os.environ.get(args.persistence_database_env),
                progress=lambda item, name=name: print(f'Running {name}: {item}', flush=True),
                checkpoint=lambda partial, name=name: write_report(redact_values(partial), args.output_dir / f'{name}.json'))
            report = redact_values(report)
            write_report(report, args.output_dir / f'{name}.json')
            requests_left -= report['metadata']['requests']
            tokens_left -= report['metadata']['estimated_reserved_tokens']
            reports.append(report)
            manifest = {'plan': plan, 'completed_batches': len(reports), 'requests_used': args.max_requests - requests_left,
                        'reserved_tokens_used': args.max_tokens - tokens_left,
                        'by_split': {split: summarize([c for r in reports for c in r['cases'] if c['split'] == split])
                                     for split in ('development', 'holdout', 'normal')},
                        'reports': [f'{n}.json' for n, _, _ in batches[:len(reports)]]}
            (args.output_dir / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
            print(f'Report written: {name}', flush=True)
        return reports
    asyncio.run(run_all())


if __name__ == '__main__':
    main()
