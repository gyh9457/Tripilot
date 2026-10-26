"""Acceptance-child observation is scoped and never changes planner results."""
import asyncio
import json
from contextlib import nullcontext
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

import pytest

from evals.travel_knowledge import acceptance_bootstrap as bootstrap
from src.application.model_actor import model_actor
from src.application.operation_context import operation_context
from src.domain.entities.trip import Trip
from src.domain.value_objects.date_range import DateRange
from src.domain.value_objects.destination import Destination
from src.infrastructure.llm import graph
from src.infrastructure.llm.knowledge import KnowledgeBundle
from src.infrastructure.llm.schemas import TripPlan


@pytest.fixture
def audit_scope(monkeypatch, tmp_path):
    admin, run = uuid4(), uuid4()
    operations = [SimpleNamespace(operation_id=uuid4(), run_id=uuid4()) for _ in range(2)]
    (tmp_path / 'manifest.json').write_text(json.dumps({
        'run_id': str(run), 'admin_id': str(admin),
        'operations': {str(op.operation_id): {} for op in operations}}))
    for key, value in {'ACCEPTANCE_DIR': str(tmp_path), 'ACCEPTANCE_ROLE': 'worker',
                       'ACCEPTANCE_RUN_ID': str(run)}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(graph, '_GRAPH', graph._GRAPH)
    monkeypatch.setattr(graph, '_validate', graph._validate)
    return admin, operations, tmp_path


def state(admin, name='海边'):
    return {'trip': Trip(admin, Destination('厦门', '中国'),
                        DateRange(date(2026, 10, 27), date(2026, 10, 27))),
            'plan': TripPlan.model_validate({'days': [{'items': [{
                'name': name, 'description': 'api_key=sk-private-secret user@example.com'}]}]}),
            'errors': [], 'attempts': 1, 'knowledge': KnowledgeBundle({'2026-10-27': []}),
            'knowledge_query': '', 'user_prompt': 'PRIVATE PROMPT NEVER RECORDED',
            'messages': [{'role': 'system', 'content': 'PRIVATE SYSTEM NEVER RECORDED'}]}


def events(path):
    file = path / 'worker-supplier.jsonl'
    return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []


async def test_scoped_concurrent_real_validation_keeps_result_identity_and_redacts(monkeypatch, audit_scope):
    admin, operations, path = audit_scope
    original, updates = graph._validate, {}

    async def validate(value):
        await asyncio.sleep(0)
        update = await original(value)
        updates[id(value)] = update
        return update

    monkeypatch.setattr(graph, '_validate', validate)
    bootstrap.install_candidate_observation()

    async def run(op, name):
        value = state(admin, name)
        with model_actor(admin), operation_context(op):
            update = await graph._validate(value)
        assert update is updates[id(value)]
        return value

    await asyncio.gather(run(operations[0], '甲地'), run(operations[1], '乙地'))
    records = events(path)
    assert len(records) == 2
    by_operation = {record['operation_id']: record for record in records}
    for op, name in zip(operations, ['甲地', '乙地'], strict=True):
        record = by_operation[str(op.operation_id)]
        assert record['run_id'] == str(op.run_id) and record['attempt'] == 1
        rounds = record['candidate_audit']['rounds']
        assert len(rounds) == 1
        assert rounds[0]['input_candidate']['days'][0]['date'] is None
        assert rounds[0]['candidate']['days'][0]['date'] == '2026-10-27'
        assert rounds[0]['candidate']['days'][0]['items'][0]['name'] == name
        assert rounds[0]['validation_errors'] == []
    raw = json.dumps(records)
    assert 'sk-private-secret' not in raw and 'user@example.com' not in raw
    assert 'PRIVATE PROMPT' not in raw and 'PRIVATE SYSTEM' not in raw
    assert (path / 'worker-supplier.jsonl').stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize('foreign', ['missing_operation', 'operation', 'actor', 'trip', 'manifest_run'])
async def test_unowned_context_is_never_recorded_but_validator_still_runs(monkeypatch, audit_scope, foreign):
    admin, operations, path = audit_scope
    update = {'errors': ['unchanged']}
    calls = []

    async def validate(value):
        calls.append(value)
        return update

    monkeypatch.setattr(graph, '_validate', validate)
    bootstrap.install_candidate_observation()
    value = state(uuid4() if foreign == 'trip' else admin)
    op = SimpleNamespace(operation_id=uuid4(), run_id=uuid4()) if foreign == 'operation' else operations[0]
    if foreign == 'manifest_run':
        monkeypatch.setenv('ACCEPTANCE_RUN_ID', str(uuid4()))
    context = nullcontext() if foreign == 'missing_operation' else operation_context(op)
    with model_actor(uuid4() if foreign == 'actor' else admin), context:
        assert await graph._validate(value) is update
    assert calls == [value] and events(path) == []


async def test_schema_rejection_records_only_parsed_none_and_bounded_errors(audit_scope):
    admin, operations, path = audit_scope
    bootstrap.install_candidate_observation()
    value = state(admin)
    value.update(plan=None, errors=['invalid schema api_key=sk-private-secret ' + 'x' * 40000])
    with model_actor(admin), operation_context(operations[0]):
        assert await graph._validate(value) == {}
    record = events(path)[0]
    assert record['candidate_missing'] is True
    entry = record['candidate_audit']['rounds'][0]
    assert entry['candidate'] is None and entry['validation_errors']['truncated']
    assert 'sk-private-secret' not in json.dumps(record)


async def test_original_exception_propagates_unchanged_without_message_capture(monkeypatch, audit_scope):
    admin, operations, path = audit_scope
    error = RuntimeError('password=private-error-secret')

    async def validate(value):
        raise error

    monkeypatch.setattr(graph, '_validate', validate)
    bootstrap.install_candidate_observation()
    with model_actor(admin), operation_context(operations[0]), pytest.raises(RuntimeError) as caught:
        await graph._validate(state(admin))
    assert caught.value is error
    record = events(path)[0]
    assert record['exception_type'] == 'RuntimeError'
    assert 'private-error-secret' not in json.dumps(record)


async def test_observation_failure_preserves_original_result(monkeypatch, audit_scope):
    admin, operations, _ = audit_scope
    update = {'errors': ['original']}

    async def validate(value):
        return update

    def unavailable(event):
        raise OSError('audit unavailable')

    monkeypatch.setattr(graph, '_validate', validate)
    monkeypatch.setattr(bootstrap, 'emit', unavailable)
    bootstrap.install_candidate_observation()
    with model_actor(admin), operation_context(operations[0]):
        assert await graph._validate(state(admin)) is update
