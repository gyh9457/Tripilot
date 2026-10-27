"""Safe request identities shared by tracing and scoped evaluation evidence."""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from src.infrastructure.llm.prompt_versions import PromptIdentity, tool_schema_digest


@dataclass(frozen=True)
class PromptCall:
    identity: PromptIdentity
    stage: str = 'initial'


_calls: ContextVar[list[dict] | None] = ContextVar('prompt_calls', default=None)


@contextmanager
def collect_prompt_calls() -> Iterator[list[dict]]:
    calls: list[dict] = []
    token = _calls.set(calls)
    try:
        yield calls
    finally:
        _calls.reset(token)


def observe_prompt_call(span, identity: PromptIdentity | None, stage: str,
                        tools: list[dict] | None, model: str,
                        *, timeout_seconds: float | None = None,
                        temperature: float | None = 0.7, max_tokens: int | None = None) -> None:
    """Record before the supplier await; never inspect messages or tool values."""
    record: dict = identity.safe_dict() if identity is not None else {'status': 'untracked'}
    record.update(stage=stage, tool_schema_digest=tool_schema_digest(tools), model=model)
    if temperature is not None and model.rsplit('/', 1)[-1] != 'kimi-k3':
        record['temperature'] = temperature
    if max_tokens is not None:
        record['max_tokens'] = max_tokens
    if timeout_seconds is not None:
        record['timeout_seconds'] = timeout_seconds
    calls = _calls.get()
    if calls is not None:
        record['call_index'] = len(calls) + 1
        calls.append(record)
    if span is not None:
        attributes = {
            'tripilot.prompt.status': record['status'],
            'tripilot.prompt.stage': stage,
            'tripilot.tools.schema_digest': record['tool_schema_digest'],
            'gen_ai.request.model': model,
        }
        if identity is not None:
            attributes['tripilot.prompt.id'] = identity.prompt_id
            attributes['tripilot.prompt.manifest_format'] = identity.manifest_format
            attributes['tripilot.prompt.knowledge_enabled'] = identity.knowledge_enabled
            if identity.digest is not None:
                attributes['tripilot.prompt.digest'] = identity.digest
        if 'temperature' in record:
            attributes['gen_ai.request.temperature'] = record['temperature']
        if timeout_seconds is not None:
            attributes['gen_ai.request.timeout_seconds'] = timeout_seconds
        if max_tokens is not None:
            attributes['gen_ai.request.max_tokens'] = max_tokens
        try:
            for name, value in attributes.items():
                span.set_attribute(name, value)
        except Exception:  # noqa: BLE001 - Export failures cannot change business outcomes.
            return
