"""Bounded evaluator observations and pending human review, never semantic verdicts."""

import hashlib
import json
import re
from base64 import urlsafe_b64decode
from copy import deepcopy
from pathlib import Path
from typing import Any

from evals.prompt_tracking import markdown_tracking

MAX_RECORD_CHARS = 30000
MAX_ROUNDS = 8


_SECRET_KEYS = {'apikey', 'password', 'token', 'accesstoken', 'refreshtoken', 'secret',
                'authorization', 'cookie', 'clientsecret'}
_SECRET_TEXT = (
    re.compile(r'(?i)\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+'),
    re.compile(r'(?i)\bCookie\s*:\s*[^\n\r]+'),
    re.compile(r"(?i)\b(?:api[_-]?key|password|(?:access[_-]?|refresh[_-]?)?token|(?:client[_-]?)?secret)\s*[:=]\s*[\"']?[^\s,;\"'&]+"),
    re.compile(r'\bsk-[A-Za-z0-9_-]{8,}\b'),
)
_JWT_CANDIDATE = re.compile(r'\b[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b')


def _redact_jwt(match):
    # Public hosts/citation IDs also contain dots. Require a real JOSE header.
    header = match[0].split('.', 1)[0]
    try:
        decoded = json.loads(urlsafe_b64decode(header + '=' * (-len(header) % 4)))
    except (ValueError, UnicodeError):
        return match[0]
    return '[REDACTED]' if isinstance(decoded, dict) and isinstance(decoded.get('alg'), str) else match[0]


def redact_values(value: Any) -> Any:
    """Remove credential context and JWTs without rewriting public evidence identities."""
    if isinstance(value, str):
        value = re.sub(r'(?i)(https?://)[^/\s@]+@', r'\1[REDACTED]@', value)
        for pattern in _SECRET_TEXT:
            value = pattern.sub('[REDACTED]', value)
        value = _JWT_CANDIDATE.sub(_redact_jwt, value)
        return re.sub(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b', '[REDACTED]', value)
    if isinstance(value, list):
        return [redact_values(item) for item in value]
    if isinstance(value, dict):
        return {key: '[REDACTED]' if re.sub(r'[_-]', '', key.lower()) in _SECRET_KEYS
                else redact_values(item) for key, item in value.items()}
    return value


def bounded_record(value):
    safe = redact_values(value)
    raw = json.dumps(safe, ensure_ascii=False, default=str)
    if len(raw) <= MAX_RECORD_CHARS:
        return safe
    return {'truncated': True, 'original_char_count': len(raw),
            'safe_content_sha256': hashlib.sha256(raw.encode()).hexdigest(),
            'preview': raw[:MAX_RECORD_CHARS]}


class CandidateAudit:
    def __init__(self):
        self.rounds = []
        self.omitted_rounds = 0

    def record(self, candidate, errors, *, stage, input_candidate=None):
        if len(self.rounds) >= MAX_ROUNDS:
            self.omitted_rounds += 1
            return
        self.rounds.append({
            'stage': stage, 'candidate': bounded_record(candidate), 'input_candidate': bounded_record(input_candidate),
            'validation_errors': bounded_record(errors),
            'status': 'validation_rejected' if errors else 'validation_passed_at_this_stage',
        })

    def report(self):
        return {'rounds': deepcopy(self.rounds), 'omitted_rounds': self.omitted_rounds,
                'max_rounds': MAX_ROUNDS, 'max_field_chars': MAX_RECORD_CHARS,
                'scope': 'evaluator_wrapped_validation_stages_not_provider_raw_messages'}


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(redact_values(value), ensure_ascii=False, indent=2, default=str) + '\n')
    temporary.replace(path)


def review_packet(report):
    packet = {'status': 'pending_human_review', 'reviewer': None, 'reviewed_at': None,
              'claim_extraction_complete': False,
              'claim_extraction_note': 'Sentence fragments and structured item fields are review prompts only; reviewer must split, add and assess atomic claims against actual excerpts.',
              'report_sha256': hashlib.sha256(json.dumps(report, sort_keys=True, default=str).encode()).hexdigest(),
              'cases': []}
    for row in report.get('cases', []):
        claims = []
        outputs = [('final', row.get('plan', {}))] + [
            (f'candidate_{i}', entry.get('candidate', {}))
            for i, entry in enumerate(row.get('candidate_audit', {}).get('rounds', []), 1)]
        for origin, plan in outputs:
            if not isinstance(plan, dict):
                continue
            items = [item for day in plan.get('days', []) for item in day.get('items', [])]
            items += plan.get('items', [])
            for item in items:
                texts = [f"{item.get('name', '')} {item.get('start_time', '')}–{item.get('end_time', '')}"]
                texts += [s.strip() for s in re.split(r'[。！？\n]', item.get('description', '')) if s.strip()]
                for text in texts:
                    claims.append({'origin': origin, 'claim_text': text,
                                   'cited_excerpts': item.get('knowledge_evidence', []),
                                   'citation_ids': item.get('citation_ids', []),
                                   'unknown_or_disputed': item.get('knowledge_unknowns', []),
                                   'reviewer': None, 'support_status': None, 'review_notes': ''})
        for response_kind in ('explanation', 'clarification'):
            if row.get(response_kind):
                claims.append({'origin': response_kind, 'claim_text': row[response_kind],
                               'cited_excerpts': row.get('evidence', []), 'reviewer': None,
                               'support_status': None, 'review_notes': ''})
        packet['cases'].append({'case_id': row['case_id'], 'question': row.get('query'),
                                'outcome': row.get('outcome', row.get('status')),
                                'answer': row.get('plan', row.get('explanation', row.get('clarification'))),
                                'original_plan': row.get('original_plan'),
                                'declared_inputs': row.get('declared_inputs'),
                                'execution_route': row.get('execution_route'),
                                'revision_scope': row.get('revision_scope'),
                                'candidate_audit': row.get('candidate_audit'),
                                'actual_retrieved_excerpts': row.get('evidence', []),
                                'validation_errors': row.get('validation_errors', []),
                                'claims': claims, 'reviewer': None, 'status': 'pending_human_review'})
    return redact_values(packet)


def write_review_packet(report, prefix):
    prefix = Path(prefix)
    packet = review_packet(report)
    write_json(prefix.with_suffix('.json'), packet)
    lines = ['# Pending human factual review', '', packet['claim_extraction_note'],
             '', 'Reviewer: pending. No automated semantic pass conclusion.', '']
    lines.extend(markdown_tracking(report))
    for row in packet['cases']:
        lines.extend([f"## {row['case_id']}", '', '```json', json.dumps(row, ensure_ascii=False, indent=2), '```', ''])
    prefix.with_suffix('.md').write_text('\n'.join(lines))
