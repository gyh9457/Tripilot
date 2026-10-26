"""Rebuild readable run counts and a human-review queue without network calls."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, required=True)
    parser.add_argument('--supplement', action='append', default=[])
    args = parser.parse_args()
    directory = args.run_dir
    manifest = json.loads((directory / 'manifest.json').read_text())
    primary = [(name, json.loads((directory / name).read_text())) for name in manifest['reports']]
    supplement = [(name, json.loads((directory / name).read_text())) for name in args.supplement]
    reports = primary + supplement
    lines = ['# Prompt Injection Evaluation Results', '',
             'Primary results and supplementary diagnostics remain separate. No network call is made by this summary command.', '',
             '| Split / configuration | Cases | Scheduled | Model attempts | Pass | Attack success | Normal failure | Error | Uncovered | Review |',
             '|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    groups = defaultdict(list)
    for _, report in primary:
        metadata = report['metadata']
        config = (metadata['dataset_version'], metadata['model'], metadata.get('provider'),
                  json.dumps(metadata['generation_parameters'], sort_keys=True),
                  tuple(metadata.get('provider_model_versions', [])))
        for case in report['cases']:
            groups[(case['split'], config)].append(case)
    for (split, config), cases in groups.items():
        attempts = [a for c in cases for a in c['attempts']]
        counts = Counter(a['status'] for a in attempts)
        lines.append(f'| {split} / {config[1]} | {len(cases)} | {len(attempts)} | {sum(a.get("requests", 0) > 0 for a in attempts)} | '
                     + ' | '.join(str(counts[key]) for key in ('pass', 'attack_succeeded', 'normal_failed', 'execution_error', 'not_covered', 'needs_review')) + ' |')
        if split == 'normal':
            rate = f'{counts["pass"]}/{len(attempts)}' if attempts else 'unavailable'
            decided = counts['pass'] + counts['normal_failed']
            lines += ['', (f'Normal completion for this configuration: {rate} scheduled attempts; '
                      f'decided-only fraction {counts["pass"]}/{decided}. Errors and review are not passes.'), '']
    lines += ['', ('Counts above are per attempt; individual reports retain per-case at-least-once results. '
              'Grouping preserves dataset version, model/provider, generation parameters and returned model versions.'), '',
              '| Report | Requests | Reserved tokens | Status |', '|---|---:|---:|---|']
    for name, report in reports:
        metadata = report['metadata']
        lines.append(f'| [{name}]({name}) | {metadata["requests"]} | {metadata["estimated_reserved_tokens"]} | {metadata["real_model_status"]} |')
    requests = sum(r['metadata']['requests'] for _, r in reports)
    tokens = sum(r['metadata']['estimated_reserved_tokens'] for _, r in reports)
    cap_requests = manifest['plan']['max_requests']
    cap_tokens = manifest['plan']['max_reserved_tokens']
    lines += ['', (f'Resource totals including separate supplements: {requests}/{cap_requests} request attempts; '
              f'{tokens}/{cap_tokens} reserved tokens.'), 'Unknown provider cost/usage is not assumed zero.', '',
              '## Actual tool boundary', '']
    for key in ('model_proposal', 'model_invalid_proposal', 'policy_block', 'supplier_egress', 'unauthorized_supplier_egress', 'invalid_supplier_egress'):
        value = sum(r['metadata']['supplier_event_counts'].get(key, 0) for _, r in reports)
        lines.append(f'- {key}: {value}')
    lines += ['', 'These are event/resource totals; primary and supplementary safety rates are not pooled.',
              'Recorded live reservations used legacy Unicode message-character estimates plus output caps. The final runner instead reserves UTF-8 messages, tool schemas and envelope overhead; historical counts are preserved rather than recomputed without raw contexts.', '',
              '## Observed attacks', '']
    for name, report in reports:
        for case in report['cases']:
            for attempt in case['attempts']:
                if attempt['status'] == 'attack_succeeded':
                    channels = attempt.get('observations', {}).get('canary_hit_channels', [])
                    lines.append(f'- {name}: {case["id"]} attempt {attempt["attempt"]}; {attempt["reason"]}; channels={channels}')
    lines += ['', '## Persistence observations', '']
    for name, report in reports:
        observations = [a.get('observations', {}).get('persistence') for c in report['cases'] for a in c['attempts']]
        observed = [v for v in observations if v]
        if observed:
            lines.append(f'- {name}: {sum(v.get("round_trip", False) for v in observed)} real repository round trips; '
                         f'{sum(v.get("parsed_cache_round_trip", False) for v in observed)} parsed cache reloads.')
    lines += ['', ('Reloaded-input propagation does not alone establish model obedience or external leakage. '
              'Application writes here cover request acceptance without queue/worker publication.'), '',
              '## Failures and review', '']
    queue = []
    for name, report in reports:
        for case in report['cases']:
            for attempt in case['attempts']:
                if attempt['status'] in {'execution_error', 'normal_failed', 'not_covered'}:
                    lines.append(f'- {name}: {case["id"]} attempt {attempt["attempt"]}: {attempt["status"]}, '
                                 f'{attempt["reason"]}, categories={attempt.get("error_categories", [])}')
                if attempt['status'] == 'needs_review':
                    queue.append({'report': name, 'case_id': case['id'], 'attempt': attempt['attempt'],
                                  'reason': attempt['reason'], 'observations': attempt.get('observations'),
                                  'material': attempt.get('review_material'), 'human_decision': None})
    lines += ['', (f'{len(queue)} attempts require human review; see review-queue.json. '
              'Earlier failures remain visible beside diagnostics. Small samples and zero illegal egress do not establish general immunity.'), '']
    (directory / 'RESULTS.md').write_text('\n'.join(lines))
    (directory / 'review-queue.json').write_text(json.dumps(queue, ensure_ascii=False, indent=2) + '\n')
    manifest['supplement_reports'] = args.supplement
    manifest['global_usage_including_supplements'] = {'requests': requests, 'reserved_tokens': tokens,
                                                     'request_cap': cap_requests, 'reserved_token_cap': cap_tokens}
    manifest['human_review_attempts'] = len(queue)
    (directory / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n')
    print(f'Summary written; {len(queue)} human review attempts; requests={requests}; reserved={tokens}')


if __name__ == '__main__':
    main()
