"""Safe prompt provenance shared by evaluation suites."""

import json

from src.infrastructure.llm.prompt_versions import definitions


def new_tracking(mode: str) -> dict:
    return {'manifest_format': 1, 'definitions': definitions(),
            'observed_calls': {}, 'execution_mode': mode}


def markdown_tracking(report: dict) -> list[str]:
    tracking = report.get('prompt_tracking')
    return ['', '## Prompt tracking', '', '```json',
            json.dumps(tracking if tracking else {'status': 'unknown'}, ensure_ascii=False, indent=2),
            '```', '']


def compare_tracking(current: dict, baseline: dict) -> dict:
    def identities(report):
        tracking = report.get('prompt_tracking') or {}
        rows = tracking.get('definitions') or []
        if tracking.get('manifest_format') != 1 or not rows:
            return None
        result = {}
        for row in rows:
            digest = row.get('digest')
            if row.get('status') != 'tracked' or not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
                return None
            result[(row.get('prompt_id'), row.get('knowledge_enabled'))] = digest
        return result

    left, right = identities(current), identities(baseline)
    status = 'unknown' if left is None or right is None else ('same' if left == right else 'changed')
    def calls(report, key):
        return sorted({str(call.get(key)) for rows in (report.get('prompt_tracking') or {}).get('observed_calls', {}).values()
                       for call in rows if call.get(key) is not None})
    return {'status': status,
            'tool_schema_digests': {'current': calls(current, 'tool_schema_digest'), 'baseline': calls(baseline, 'tool_schema_digest')},
            'knowledge_enabled': {'current': calls(current, 'knowledge_enabled'), 'baseline': calls(baseline, 'knowledge_enabled')}}
