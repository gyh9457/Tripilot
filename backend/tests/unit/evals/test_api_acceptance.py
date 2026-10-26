"""Safety protocol tests never load the operator's .env or contact suppliers."""
import importlib
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker


def module():
    spec = importlib.util.find_spec('evals.travel_knowledge.api_acceptance')
    assert spec is not None, 'fixed acceptance harness is missing'
    return importlib.import_module('evals.travel_knowledge.api_acceptance')


def test_default_is_offline_dry_run():
    a = module()
    args = a.parser().parse_args([])
    assert not args.execute and not args.preflight and not args.cleanup


def test_manifest_preallocates_before_http_and_rejects_foreign_ids(tmp_path):
    a = module()
    manifest = a.Manifest.create(tmp_path, str(uuid4()))
    conversation = manifest.conversation('main')
    operation = manifest.operation(conversation, 'initial', 'fixed text')
    saved = json.loads((tmp_path / 'manifest.json').read_text())
    assert saved['operations'][operation]['conversation_id'] == conversation
    assert saved['operations'][operation]['text'] == 'fixed text'
    with pytest.raises(a.Stop, match='unowned'):
        manifest.require('operations', str(uuid4()))
    assert a.Manifest.load(tmp_path).data == manifest.data


def test_cancel_requested_and_live_permits_never_count_as_drained():
    a = module()
    assert not a.drained({'state': 'cancel_requested', 'permits': []})
    assert not a.drained({'state': 'interrupted', 'permits': ['permit']})
    assert a.drained({'state': 'interrupted', 'permits': []})


@pytest.mark.parametrize('url', ['https://evil.example', 'http://127.0.0.1.evil:8000',
                                'http://user:password@127.0.0.1:8000', 'http://localhost:8000/x'])
def test_token_never_sent_to_nonliteral_loopback(url):
    a = module()
    with pytest.raises(a.Stop):
        a.validate_base_url(url)


def test_budget_blocks_shared_usage_shortage_utc_rollover_and_deadline():
    a = module()
    now = datetime.now(UTC)
    base = {'day': now.date().isoformat(), 'user': 10, 'global': 30,
            'user_remaining': 200, 'global_remaining': 200}
    budget = a.Budget(base, now.timestamp())
    budget.check(base, 10, now.timestamp())
    with pytest.raises(a.Stop, match='budget'):
        budget.check({**base, 'user': 97}, 10, now.timestamp())
    with pytest.raises(a.Stop, match='quota'):
        budget.check({**base, 'global_remaining': 9}, 10, now.timestamp())
    with pytest.raises(a.Stop, match='UTC'):
        budget.check({**base, 'day': (now + timedelta(days=1)).date().isoformat()}, 1, now.timestamp())
    with pytest.raises(a.Stop, match='wallclock'):
        budget.check(base, 10, now.timestamp() + 5000)


def test_snapshot_and_outside_scope_checks_include_evidence_and_unknowns():
    a = module()
    baseline = {'days': [{'day_number': 1, 'items': [
        {'id': 'a', 'name': 'A', 'order': 0, 'start_time': '09:00:00', 'end_time': '10:00:00',
         'knowledge_evidence': [{'citation_id': 'source:1'}], 'knowledge_unknowns': ['unknown']},
        {'id': 'b', 'name': 'B', 'order': 1, 'start_time': '14:00:00', 'end_time': '15:00:00',
         'knowledge_evidence': [{'citation_id': 'source:2'}], 'knowledge_unknowns': ['unknown']},
    ]}]}
    changed = json.loads(json.dumps(baseline))
    changed['days'][0]['items'][0]['name'] = 'C'
    a.assert_outside_scope(baseline, changed, {'day_number': 1, 'period': 'morning', 'target_item_ids': ['a']})
    changed['days'][0]['items'][1]['knowledge_unknowns'] = []
    with pytest.raises(a.Stop, match='outside'):
        a.assert_outside_scope(baseline, changed, {'day_number': 1, 'period': 'morning', 'target_item_ids': ['a']})


async def test_bootstrap_scan_is_noop_before_lifecycle(monkeypatch, tmp_path):
    module()
    from evals.travel_knowledge import acceptance_bootstrap as b
    from src.infrastructure.jobs import maintenance, readiness
    async def forbidden():
        pytest.fail('global maintenance must never execute')
    monkeypatch.setattr(maintenance, 'scan_once', forbidden)
    monkeypatch.setattr(readiness, 'STATUS_FILE', readiness.STATUS_FILE)
    monkeypatch.setenv('ACCEPTANCE_DIR', str(tmp_path))
    monkeypatch.setenv('ACCEPTANCE_ROLE', 'worker')
    monkeypatch.setenv('ACCEPTANCE_RUN_ID', str(uuid4()))
    b.install_isolation()
    task = await maintenance.start_maintenance()
    import asyncio
    await asyncio.sleep(0)
    await maintenance.stop_maintenance(task)
    assert readiness.STATUS_FILE == tmp_path / 'worker-ready.json'


def test_interruption_requires_pending_worker_supplier_not_finished_api_parse():
    a = module()
    events = [{'event': 'supplier_started', 'role': 'api', 'kind': 'chat', 'call_id': 'parse'}]
    assert not a.pending_worker_supplier(events)
    events.append({'event': 'supplier_started', 'role': 'worker', 'kind': 'embedding', 'call_id': 'embed'})
    assert a.pending_worker_supplier(events)
    events.append({'event': 'supplier_succeeded', 'role': 'worker', 'kind': 'embedding', 'call_id': 'embed'})
    assert not a.pending_worker_supplier(events)


def test_public_empty_evidence_arrays_equal_optional_snapshot_fields():
    a = module()
    saved = [{'day_number': 1, 'items': [{'id': 'a'}]}]
    public = [{'day_number': 1, 'items': [{'id': 'a', 'knowledge_evidence': [], 'knowledge_unknowns': []}]}]
    assert a.canonical_days(saved) == a.canonical_days(public)
    public[0]['items'][0]['knowledge_unknowns'] = ['unverified']
    assert a.canonical_days(saved) != a.canonical_days(public)


async def test_auth_cookie_is_never_sent_to_unowned_api(tmp_path):
    from types import SimpleNamespace

    import httpx
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    audit = SimpleNamespace()
    async def forbidden_token():
        pytest.fail('token must not be minted for an unowned API')
    audit.token = forbidden_token
    h = a.Harness(m, audit, 'http://127.0.0.1:28080', 'http://localhost:3000')
    await h.client.aclose()
    async def handler(request):
        assert 'cookie' not in request.headers
        return httpx.Response(200, json={'ok': True})
    h.client = httpx.AsyncClient(base_url='http://127.0.0.1:28080/api/v1/',
                               transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(a.Stop, match='owned API'):
            await h.request('GET', 'usage/me')
    finally:
        await h.client.aclose()


async def test_cleanup_recovers_only_recorded_ids_and_waits_past_cancel_requested(tmp_path):
    from types import SimpleNamespace
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    conv = m.conversation('main')
    identifier = m.operation(conv, 'lost_response', 'text')
    observed = []
    rows = iter([{'state': 'running', 'permits': ['held']},
                 {'state': 'cancel_requested', 'permits': ['held']},
                 {'state': 'interrupted', 'permits': []}])
    async def read(exact):
        assert exact == identifier
        observed.append(exact)
        return next(rows)
    h = a.Harness(m, SimpleNamespace(operation=read), 'http://127.0.0.1:28080', 'http://localhost:3000')
    cancels = []
    async def request(method, path):
        cancels.append((method, path))
        return {'state': 'cancel_requested'}
    h.request = request
    try:
        assert await h.cleanup()
        assert len(observed) == 3
        assert cancels == [('POST', f'operations/{identifier}/cancel')]
        assert m.data['cleanup']['safe_to_stop']
    finally:
        await h.client.aclose()


def test_mismatched_sse_run_never_counts_as_publication(tmp_path):
    a = module()
    row = {'operation_id': 'op', 'run_id': 'actual', 'state': 'succeeded'}
    a.atomic_json(tmp_path / 'op-sse.json', [{'run_id': 'foreign', 'stage': 'completed'}])
    with pytest.raises(a.Stop, match='matching terminal'):
        a.assert_sse_terminal(tmp_path, row)


def test_bootstrap_uses_full_original_arq_settings():
    module()
    from arq.worker import get_kwargs

    from src.infrastructure.jobs.worker import WorkerSettings
    settings = get_kwargs(dict(vars(WorkerSettings)))
    assert settings['functions'] and settings['on_startup'] and settings['on_shutdown']
    assert settings['redis_settings'] and settings['job_timeout']


async def test_manifest_is_on_disk_before_turn_write_and_lost_response_is_not_retried(tmp_path):
    import time
    from types import SimpleNamespace
    a = module()
    manifest = a.Manifest.create(tmp_path, str(uuid4()))
    conv = manifest.conversation('main')
    quota = {'day': datetime.now(UTC).date().isoformat(), 'user': 0, 'global': 0,
             'user_remaining': 1000, 'global_remaining': 1000}
    async def available():
        return None
    async def usage():
        return quota
    async def absent(kind, identifier):
        assert identifier in json.loads((tmp_path / 'manifest.json').read_text())[kind]
    h = a.Harness(manifest, SimpleNamespace(capacity_available=available, quota=usage, absent=absent),
                  'http://127.0.0.1:28080', 'http://localhost:3000')
    h.budget = a.Budget(quota, time.time())
    writes = []
    async def lost(method, path, body):
        saved = json.loads((tmp_path / 'manifest.json').read_text())
        assert saved['operations'][body['message_id']]['conversation_id'] == conv
        writes.append(body['message_id'])
        raise TimeoutError('response lost')
    h.request = lost
    try:
        with pytest.raises(TimeoutError):
            await h.turn(conv, 'initial', 'fixed text')
        assert len(writes) == len(manifest.data['operations']) == 1
    finally:
        await h.client.aclose()


async def test_cleanup_retains_exact_residual_and_never_claims_safe_shutdown(tmp_path):
    from types import SimpleNamespace
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    conv = m.conversation('main')
    operation = m.operation(conv, 'initial', 'text')
    async def read(identifier):
        assert identifier == operation
        raise RuntimeError('a secret-bearing storage message')
    h = a.Harness(m, SimpleNamespace(operation=read), 'http://127.0.0.1:28080', 'http://localhost:3000')
    try:
        assert not await h.cleanup()
        assert m.data['cleanup']['remaining'] == [{'operation_id': operation, 'error_type': 'RuntimeError'}]
        assert 'secret-bearing' not in (tmp_path / 'manifest.json').read_text()
    finally:
        await h.client.aclose()


def test_foreign_service_guard_rejects_before_any_connection(monkeypatch):
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('isolated_acceptance_protocol',
        Path(__file__).parents[2] / 'integration' / 'test_api_acceptance_protocol.py')
    assert spec and spec.loader
    protocol = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(protocol)
    monkeypatch.setenv('DATABASE_URL_TEST', 'postgresql+asyncpg://user:unused@127.0.0.1:5432/tripilot_dev')
    monkeypatch.setenv('REDIS_URL_TEST', 'redis://127.0.0.1:26380/15')
    with pytest.raises(AssertionError):
        protocol.isolated_urls()
    monkeypatch.setenv('DATABASE_URL_TEST', 'postgresql+asyncpg://user:unused@127.0.0.1:26544/tripilot_test')
    monkeypatch.setenv('REDIS_URL_TEST', 'redis://127.0.0.1:6379/15')
    with pytest.raises(AssertionError):
        protocol.isolated_urls()


def test_dry_run_does_not_import_runtime_or_load_env(tmp_path):
    import subprocess
    import sys
    result = subprocess.run([sys.executable, '-m', 'evals.travel_knowledge.api_acceptance',
                             '--env-file', str(tmp_path / 'does-not-exist')],
                            check=True, capture_output=True, text=True, timeout=10)
    assert json.loads(result.stdout)['mode'] == 'DRY_RUN'
    assert not list(tmp_path.iterdir())


async def test_missing_row_after_lost_http_response_is_not_proof_of_drain(tmp_path):
    from types import SimpleNamespace
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    identifier = m.operation(m.conversation('main'), 'initial', 'text')
    m.data['operations'][identifier]['request_started'] = True
    async def not_yet_visible(_identifier):
        return None
    h = a.Harness(m, SimpleNamespace(operation=not_yet_visible), 'http://127.0.0.1:28080', 'http://localhost:3000')
    try:
        assert not await h.cleanup()
        assert m.data['cleanup']['remaining'] == [{'operation_id': identifier, 'state': 'request_outcome_unknown'}]
    finally:
        await h.client.aclose()


@pytest.fixture
def offline_execution(monkeypatch):
    """Exercise real orchestration/final reporting without env, DB or suppliers."""
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from src.infrastructure.config import settings
    from src.infrastructure.persistence import database
    a = module()
    admin_id = str(uuid4())
    quota = {'day': datetime.now(UTC).date().isoformat(), 'user': 0, 'global': 0,
             'user_remaining': 1000, 'global_remaining': 5000}
    audit = SimpleNamespace(version=0, manifest=None, identity=AsyncMock(return_value=admin_id),
                            quota=AsyncMock(return_value=quota), capacity=AsyncMock(return_value={}))
    monkeypatch.setattr(a, 'load_environment', lambda args: {})
    monkeypatch.setattr(a, 'Audit', lambda: audit)
    monkeypatch.setattr(a, 'source_fingerprint', dict)
    monkeypatch.setattr(settings, 'knowledge_enabled', True)
    monkeypatch.setattr(database, 'dispose_database', AsyncMock())
    return a


@pytest.mark.parametrize('stall_at', ['ping', 'close'])
async def test_stalled_redis_preflight_is_bounded_and_reported(offline_execution, monkeypatch, tmp_path, stall_at):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import redis.asyncio
    a = offline_execution
    async def stall(*args):
        await asyncio.Event().wait()
    connection = SimpleNamespace(ping=AsyncMock(return_value=True),
        info=AsyncMock(return_value={'run_id': 'owned', 'redis_version': 'test'}),
        dbsize=AsyncMock(return_value=0), aclose=AsyncMock())
    setattr(connection, 'ping' if stall_at == 'ping' else 'aclose', stall)
    monkeypatch.setattr(redis.asyncio, 'from_url', lambda *args, **kwargs: connection)
    monkeypatch.setattr(a, 'REDIS_CHECK_SECONDS', 0.02, raising=False)
    monkeypatch.setattr(a, 'RESOURCE_CLOSE_SECONDS', 0.02, raising=False)
    args = a.parser().parse_args(['--preflight', '--output', str(tmp_path),
                                 '--redis-url', 'redis://127.0.0.1:26380/0', '--redis-run-id', 'owned'])
    # Outer timer is a test watchdog; the harness must fail before it fires.
    started = asyncio.get_running_loop().time()
    with pytest.raises(a.Stop):
        await asyncio.wait_for(a.execute(args), 0.5)
    assert asyncio.get_running_loop().time() - started < 0.3
    assert json.loads((tmp_path / 'manifest.json').read_text())['result'] == 'FAIL'
    assert 'FAIL' in (tmp_path / 'report.md').read_text()


async def test_second_popen_failure_stops_only_started_child_and_still_reports(offline_execution, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    a = offline_execution
    monkeypatch.setattr(a, 'check_redis', AsyncMock(return_value={}))
    stopped = []
    api = SimpleNamespace(pid=12345, returncode=0, poll=lambda: None,
                          terminate=lambda: stopped.append('api'), wait=lambda **kwargs: 0)
    def spawn(*args, **kwargs):
        if kwargs['env']['ACCEPTANCE_ROLE'] == 'worker':
            raise OSError('do not expose this message')
        return api
    monkeypatch.setattr(a.subprocess, 'Popen', spawn)
    args = a.parser().parse_args(['--execute', '--output', str(tmp_path)])
    with pytest.raises(a.Stop):
        await a.execute(args)
    assert stopped == ['api']
    manifest = json.loads((tmp_path / 'manifest.json').read_text())
    assert manifest['processes']['api']['state'] == 'exited'
    assert manifest['processes']['worker']['error_type'] == 'OSError'
    assert manifest['result'] == 'FAIL'
    assert 'FAIL' in (tmp_path / 'report.md').read_text()
    assert 'do not expose' not in (tmp_path / 'manifest.json').read_text()


async def test_natural_timeout_without_same_run_injection_cannot_pass(tmp_path):
    import time
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    identifier = m.operation(m.conversation('main'), 'partial_interruption', 'text')
    row = {'operation_id': identifier, 'run_id': 'run', 'trip_id': None,
           'state': 'timed_out', 'run_state': 'timed_out', 'permits': []}
    h = a.Harness(m, SimpleNamespace(operation=AsyncMock(return_value=row)),
                  'http://127.0.0.1:28080', 'http://localhost:3000')
    h.budget = a.Budget({}, time.time())
    h.request = AsyncMock(return_value={'state': 'timed_out'})
    try:
        with pytest.raises(a.Stop, match='injection'):
            await h.wait(identifier, interruption=True)
    finally:
        await h.client.aclose()


def test_broadened_server_scope_cannot_exempt_out_of_request_items():
    a = module()
    assert hasattr(a, 'assert_requested_scope'), 'request-derived scope verifier missing'
    before = {'days': [{'id': 'day1', 'day_number': 1, 'date': '2026-10-27', 'items': [
        {'id': 'morning', 'order': 0, 'type': 'attraction', 'start_time': '09:00:00', 'end_time': '10:00:00'},
        {'id': 'afternoon', 'order': 1, 'type': 'attraction', 'start_time': '14:00:00', 'end_time': '15:00:00'},
        {'id': 'hotel', 'order': 2, 'type': 'hotel', 'start_time': None, 'end_time': None}]}]}
    reported = {'day_id': 'day1', 'day_number': 1, 'date': '2026-10-27', 'period': 'day',
                'target_item_ids': ['morning', 'afternoon'], 'protected_item_ids': ['hotel'],
                'protected_day_ids': []}
    with pytest.raises(a.Stop, match='requested scope'):
        a.assert_requested_scope(before, 1, 'morning', reported)
    reported.update(period='morning', target_item_ids=['morning'],
                    protected_item_ids=['afternoon', 'hotel'])
    requested = a.assert_requested_scope(before, 1, 'morning', reported)
    changed = json.loads(json.dumps(before))
    changed['days'][0]['items'][1]['end_time'] = '16:00:00'
    with pytest.raises(a.Stop, match='outside'):
        a.assert_outside_scope(before, changed, requested)


async def test_stalled_readiness_redis_obeys_whole_attempt_deadline(monkeypatch, tmp_path):
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import redis.asyncio
    a = module()
    m = a.Manifest.create(tmp_path, str(uuid4()))
    a.atomic_json(tmp_path / 'worker-ready.json', {'pid': 12, 'instance': 'owned'})
    async def stall(*args):
        await asyncio.Event().wait()
    connection = SimpleNamespace(get=stall, aclose=stall)
    monkeypatch.setattr(redis.asyncio, 'from_url', lambda *args, **kwargs: connection)
    monkeypatch.setattr(a, 'READINESS_SECONDS', 0.03)
    monkeypatch.setattr(a, 'REDIS_CHECK_SECONDS', 0.02)
    monkeypatch.setattr(a, 'RESOURCE_CLOSE_SECONDS', 0.02)
    h = SimpleNamespace(m=m, client=SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(
        status_code=200, headers={'x-acceptance-run': m.data['run_id']}))))
    with pytest.raises(a.Stop, match='readiness timeout'):
        await asyncio.wait_for(a.services_ready(h, {'worker': SimpleNamespace(pid=12, poll=lambda: None)}), 0.3)


def test_injection_receipt_must_match_operation_run_supplier_and_permit():
    a = module()
    row = {'operation_id': 'op', 'run_id': 'run', 'run_owner': None}
    worker = {'owner': 'worker', 'pid': 42}
    record = {'operation_id': 'op', 'run_id': 'run', 'owner': 'worker', 'state': 'sent',
              'kind': 'ARQ handle_sig', 'pid': 42,
              'supplier': {'operation_id': 'op', 'run_id': 'run', 'role': 'worker',
                           'event': 'supplier_started', 'kind': 'embedding', 'call_id': 'call'},
              'permits': [{'kind': 'model', 'owner': 'worker'}]}
    a.assert_injection(record, row, worker)
    for field, value in [('operation_id', 'foreign'), ('run_id', 'foreign'), ('state', 'intent'),
                         ('owner', 'foreign'), ('pid', 43), ('supplier', {}),
                         ('supplier', {'operation_id': 'op', 'run_id': 'foreign', 'role': 'worker'}),
                         ('permits', [{'kind': 'model', 'owner': 'foreign'}])]:
        with pytest.raises(a.Stop, match='injection'):
            a.assert_injection({**record, field: value}, row, worker)
    for foreign_worker in (None, {'owner': 'foreign', 'pid': 42}, {'owner': 'worker', 'pid': 43}):
        with pytest.raises(a.Stop, match='injection'):
            a.assert_injection(record, row, foreign_worker)


@pytest.fixture
def task_quota(monkeypatch, tmp_path):
    from evals.travel_knowledge import acceptance_bootstrap as b
    from src.infrastructure.model_quota import ModelQuota
    a = module()
    assert hasattr(b, 'install_task_budget'), 'task admission guard missing'
    admin = uuid4()
    m = a.Manifest.create(tmp_path, str(admin))
    operation = m.operation(m.conversation('main'), 'initial', 'fixed')
    charges = []
    async def normal_consume(self, user_id):
        charges.append(user_id)
    monkeypatch.setattr(ModelQuota, 'consume', normal_consume)
    monkeypatch.setenv('ACCEPTANCE_DIR', str(tmp_path))
    monkeypatch.setenv('ACCEPTANCE_RUN_ID', m.data['run_id'])
    b.install_task_budget()
    return a, m, admin, operation, charges, ModelQuota(async_sessionmaker(), user_limit=1000, global_limit=5000)


async def test_task_gate_caps_failed_embedding_retries_before_normal_quota(task_quota, monkeypatch):
    from contextlib import asynccontextmanager
    from datetime import date
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from src.application.operation_context import operation_context
    from src.domain.exceptions import ModelAdmissionError
    from src.infrastructure.knowledge import retrieval
    from src.infrastructure.llm import knowledge
    a, m, admin, operation, charges, quota = task_quota
    async def embedding_failure(query):
        await quota.consume(admin)
        raise RuntimeError('supplier unavailable')
    @asynccontextmanager
    async def empty_session(*args):
        yield SimpleNamespace(execute=AsyncMock(return_value=SimpleNamespace(all=list)))
    monkeypatch.setattr(retrieval, 'bounded_session', empty_session)
    retriever = retrieval.PgKnowledgeRetriever(None, SimpleNamespace(embed=embedding_failure))
    monkeypatch.setattr(knowledge, 'get_knowledge_retriever', lambda: retriever)
    trip = SimpleNamespace(destination=SimpleNamespace(city='厦门'),
        date_range=SimpleNamespace(start_date=date(2026, 10, 27), num_days=2))
    with operation_context(SimpleNamespace(operation_id=operation)):
        await knowledge.gather_knowledge(trip, 'fixed query')
        assert len(charges) == 8  # Failed vectors are not cached: 4 places x 2 dates.
        assert retriever._query_vectors == {}
        budget = json.loads((m.directory / 'call-budget.json').read_text())
        budget['used'] = 94
        a.atomic_json(m.directory / 'call-budget.json', budget)
        with pytest.raises(ModelAdmissionError):
            await knowledge.gather_knowledge(trip, 'fixed query')
    assert len(charges) == 10  # Only slots 95 and 96 reach the unchanged quota boundary.
    assert json.loads((m.directory / 'call-budget.json').read_text())['used'] == 96


async def test_task_gate_rejects_foreign_identity_day_and_lock(task_quota):
    import fcntl
    from types import SimpleNamespace

    from src.application.operation_context import operation_context
    from src.domain.exceptions import ModelAdmissionError
    a, m, admin, operation, charges, quota = task_quota
    path = m.directory / 'call-budget.json'
    with pytest.raises(ModelAdmissionError):
        await quota.consume(admin)  # No admitted operation.
    with operation_context(SimpleNamespace(operation_id=str(uuid4()))), pytest.raises(ModelAdmissionError):
        await quota.consume(admin)
    with operation_context(SimpleNamespace(operation_id=operation)):
        with pytest.raises(ModelAdmissionError):
            await quota.consume(uuid4())
        with (m.directory / 'call-budget.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            with pytest.raises(ModelAdmissionError):
                await quota.consume(admin)
        budget = json.loads(path.read_text())
        budget['day'] = '2000-01-01'
        a.atomic_json(path, budget)
        with pytest.raises(ModelAdmissionError):
            await quota.consume(admin)
    assert not charges
    assert json.loads(path.read_text())['used'] == 0


def test_process_only_knowledge_override_retains_original(monkeypatch, tmp_path):
    import os
    import sys
    a = module()
    env = tmp_path / 'original.env'
    env.write_text('KNOWLEDGE_ENABLED=false\nREDIS_URL=redis://localhost:6379/0\n')
    original = env.read_bytes()
    monkeypatch.delitem(sys.modules, 'src.infrastructure.config', raising=False)
    monkeypatch.setattr(os, 'environ', os.environ.copy())
    args = a.parser().parse_args(['--preflight', '--env-file', str(env),
        '--redis-url', 'redis://127.0.0.1:26381/0', '--redis-run-id', 'owned'])
    recorded = a.load_environment(args)
    assert recorded['KNOWLEDGE_ENABLED'] == 'false'
    assert os.environ['KNOWLEDGE_ENABLED'] == 'true'
    assert env.read_bytes() == original


def test_expected_shape_reservations_include_uncached_embedding_failures():
    a = module()
    assert a.TURN_RESERVES['initial'] == 1 + 8 + 8 + 2
    assert a.TURN_RESERVES['full'] == 19
    assert a.TURN_RESERVES['partial'] == 1 + 4 + 3


async def test_shutdown_failure_is_durable_and_does_not_skip_other_child(offline_execution, monkeypatch, tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    a = offline_execution
    monkeypatch.setattr(a, 'check_redis', AsyncMock(return_value={}))
    monkeypatch.setattr(a, 'services_ready', AsyncMock(side_effect=a.Stop('startup failed')))
    stopped = []
    def spawn(*args, **kwargs):
        role = kwargs['env']['ACCEPTANCE_ROLE']
        def terminate():
            stopped.append(role)
            if role == 'worker':
                raise OSError('secret detail')
        return SimpleNamespace(pid=12, returncode=0, poll=lambda: None, terminate=terminate, wait=lambda **kwargs: 0)
    monkeypatch.setattr(a.subprocess, 'Popen', spawn)
    args = a.parser().parse_args(['--execute', '--output', str(tmp_path)])
    with pytest.raises(a.Stop):
        await a.execute(args)
    result = json.loads((tmp_path / 'manifest.json').read_text())
    assert stopped == ['worker', 'api']
    assert result['processes']['worker']['state'] == 'shutdown_pending_no_hardkill'
    assert result['processes']['api']['state'] == 'exited'
    assert result['result'] == 'FAIL' and 'FAIL' in (tmp_path / 'report.md').read_text()


async def test_failed_normal_quota_does_not_refund_task_slot(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from evals.travel_knowledge import acceptance_bootstrap as b
    from src.application.operation_context import operation_context
    from src.domain.exceptions import ModelQuotaUnavailableError
    from src.infrastructure.model_quota import ModelQuota
    a = module()
    admin = uuid4()
    manifest = a.Manifest.create(tmp_path, str(admin))
    operation = manifest.operation(manifest.conversation('main'), 'initial', 'fixed')
    async def unavailable(self, user_id):
        raise ModelQuotaUnavailableError('normal SQL quota unavailable')
    monkeypatch.setattr(ModelQuota, 'consume', unavailable)
    monkeypatch.setenv('ACCEPTANCE_DIR', str(tmp_path))
    monkeypatch.setenv('ACCEPTANCE_RUN_ID', manifest.data['run_id'])
    b.install_task_budget()
    with operation_context(SimpleNamespace(operation_id=operation)), pytest.raises(ModelQuotaUnavailableError):
        await ModelQuota(async_sessionmaker(), user_limit=1000, global_limit=5000).consume(admin)
    assert json.loads((tmp_path / 'call-budget.json').read_text())['used'] == 1


async def test_sent_injection_survives_terminal_owner_release(tmp_path):
    import time
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    a = module()
    manifest = a.Manifest.create(tmp_path, str(uuid4()))
    operation = manifest.operation(manifest.conversation('main'), 'partial_interruption', 'fixed')
    manifest.data['processes'] = {'worker': {'pid': 42, 'owner': 'owned-worker', 'state': 'started'}}
    manifest.data['interruption'] = {'operation_id': operation, 'run_id': 'run',
        'owner': 'owned-worker', 'state': 'sent', 'kind': 'ARQ handle_sig', 'pid': 42,
        'supplier': {'operation_id': operation, 'run_id': 'run', 'role': 'worker',
                     'event': 'supplier_started', 'kind': 'embedding', 'call_id': 'call'},
        'permits': [{'kind': 'model', 'owner': 'owned-worker'}]}
    # Normal _finish releases owner_instance and permits before the final audit read.
    row = {'operation_id': operation, 'run_id': 'run', 'trip_id': None, 'run_owner': None,
           'state': 'interrupted', 'run_state': 'interrupted', 'permits': []}
    harness = a.Harness(manifest, SimpleNamespace(operation=AsyncMock(return_value=row)),
                       'http://127.0.0.1:28080', 'http://localhost:3000')
    harness.budget = a.Budget({}, time.time())
    harness.request = AsyncMock(return_value={'state': 'interrupted'})
    try:
        assert await harness.wait(operation, interruption=True) == row
    finally:
        await harness.client.aclose()


def test_acceptance_full_command_respects_explicit_entire_itinerary_contract():
    from datetime import date, time

    from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
    from src.domain.services.itinerary_revision import resolve_revision, snapshot_trip
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.time_slot import TimeSlot

    a = module()
    trip = Trip(uuid4(), Destination('厦门', '中国'),
                DateRange(date(2026, 10, 27), date(2026, 10, 28)), status=TripStatus.GENERATED)
    trip.days = [Day(day_number=number, date=date(2026, 10, 26 + number), items=[
        TripItem(name=name, time_slot=TimeSlot(time(hour), time(hour + 1)), order=order)
        for order, (name, hour) in enumerate(stops, 1)]) for number, stops in [
            (1, [('厦门市博物馆主馆', 9), ('厦门园林植物园', 14)]),
            (2, [('菽庄花园', 9), ('胡里山炮台', 14)])]]
    baseline = snapshot_trip(trip)
    old_request = ('请整体重新规划这两天行程，重新调整四个景点的日期或顺序，'
        '保留2026年10月27日至28日、2名成人、中等预算、适中节奏，'
        '保留厦门市博物馆主馆、厦门园林植物园、菽庄花园、胡里山炮台。确认生成。')
    assert resolve_revision(trip, old_request).mode == 'clarification'
    assert resolve_revision(trip, a.FULL).mode == 'full'
    assert snapshot_trip(trip) == baseline


def partial_command_baseline():
    from datetime import date, time

    from src.domain.entities.trip import Day, Trip, TripItem, TripStatus
    from src.domain.value_objects.date_range import DateRange
    from src.domain.value_objects.destination import Destination
    from src.domain.value_objects.time_slot import TimeSlot

    trip = Trip(uuid4(), Destination('厦门', '中国'),
                DateRange(date(2026, 10, 27), date(2026, 10, 28)), status=TripStatus.GENERATED)
    schedules = [
        [('厦门园林植物园', '08:30', '11:30'), ('午餐', '11:50', '12:50'),
         ('厦门市博物馆主馆', '13:40', '16:30'), ('晚餐', '17:15', '18:30')],
        [('厦门邮轮中心厦鼓码头', '07:45', '08:30'), ('菽庄花园', '09:00', '11:15'),
         ('午餐', '12:30', '13:30'), ('胡里山炮台', '14:00', '16:00')],
    ]
    trip.days = [Day(day_number=number, date=date(2026, 10, 26 + number), items=[
        TripItem(name=name, time_slot=TimeSlot(time.fromisoformat(start), time.fromisoformat(end)), order=index)
        for index, (name, start, end) in enumerate(items, 1)])
        for number, items in enumerate(schedules, 1)]
    return trip


def test_acceptance_partial_command_resolves_only_supported_day_period():
    from src.domain.services.itinerary_revision import resolve_revision, snapshot_trip

    a = module()
    trip = partial_command_baseline()
    before = snapshot_trip(trip)
    old = ('只修改第1天上午，调整范围内游览开始时间或先后顺序，'
           '保留已有四个必去景点，保留官方依据和待确认事项，范围外所有安排保持不变。确认修改。')
    assert resolve_revision(trip, old).mode == 'clarification'
    result = resolve_revision(trip, a.partial_instruction(2, 'morning'))
    assert result.mode == 'partial' and result.scope is not None
    checked = a.assert_requested_scope(before, 2, 'morning', result.scope.to_dict())
    assert checked['target_item_ids'] == [str(item.id) for item in trip.days[1].items[:2]]
    assert str(trip.days[0].id) in checked['protected_day_ids']
    assert snapshot_trip(trip) == before


def test_acceptance_scope_picker_skips_cross_noon_and_cross_evening_periods():
    from src.domain.services.itinerary_revision import resolve_revision, snapshot_trip

    a = module()
    trip = partial_command_baseline()
    snapshot = snapshot_trip(trip)
    day, period = a.choose_scope(snapshot)
    assert (day, period) == (2, 'morning')
    resolution = resolve_revision(trip, a.partial_instruction(day, period))
    assert resolution.mode == 'partial' and resolution.scope is not None
    checked = a.assert_requested_scope(snapshot, day, period, resolution.scope.to_dict())
    assert checked['protected_item_ids'] == [str(item.id) for item in trip.days[0].items + trip.days[1].items[2:]]


def protected_order_baseline():
    from copy import deepcopy

    before = {'days': [
        {'id': 'day1', 'day_number': 1, 'date': '2026-10-27', 'items': [
            {'id': 'outside', 'name': 'outside', 'order': 1}]},
        {'id': 'day2', 'day_number': 2, 'date': '2026-10-28', 'cover_image': 'old-image', 'items': [
            {'id': key, 'name': key, 'order': index, 'start_time': '14:00',
             'knowledge_evidence': [{'citation_id': key}], 'knowledge_unknowns': ['unknown']}
            for index, key in enumerate(['a', 'b', 'c', 'd', 'e'], 1)]}]}
    after = deepcopy(before)
    after['days'][1]['cover_image'] = None
    for index, item in enumerate(after['days'][1]['items']):
        item['order'] = index
        if item['id'] in {'a', 'b'}:
            item.update(id='new-' + item['id'], name='changed')
    return before, after, {'day_number': 2, 'target_item_ids': ['a', 'b']}


def test_protected_order_accepts_ordinal_normalization_without_content_change():
    before, after, scope = protected_order_baseline()
    module().assert_outside_scope(before, after, scope)


@pytest.mark.parametrize(('field', 'value'), [
    ('name', 'tampered'), ('start_time', '16:00'), ('knowledge_evidence', []),
    ('knowledge_unknowns', []), ('id', 'foreign'),
])
def test_protected_order_still_rejects_every_nonordinal_content_change(field, value):
    a = module()
    before, after, scope = protected_order_baseline()
    after['days'][1]['items'][2][field] = value
    with pytest.raises(a.Stop, match='outside'):
        a.assert_outside_scope(before, after, scope)


@pytest.mark.parametrize('change', ['edited_day_id', 'edited_date', 'other_day_order', 'relative_order'])
def test_protected_order_keeps_day_identity_and_relative_sequence_strict(change):
    a = module()
    before, after, scope = protected_order_baseline()
    if change == 'edited_day_id':
        after['days'][1]['id'] = 'foreign-day'
    elif change == 'edited_date':
        after['days'][1]['date'] = '2026-10-29'
    elif change == 'other_day_order':
        after['days'][0]['items'][0]['order'] = 0
    else:
        items = after['days'][1]['items']
        items[2], items[3] = items[3], items[2]
        for index, item in enumerate(items):
            item['order'] = index
    with pytest.raises(a.Stop, match='outside'):
        a.assert_outside_scope(before, after, scope)


@pytest.mark.parametrize('invalid', [None, True, 1.5, '2', -1, float('nan'), 1, 7])
def test_protected_order_rejects_invalid_or_nonincreasing_display_order(invalid):
    a = module()
    before, after, scope = protected_order_baseline()
    after['days'][1]['items'][2]['order'] = invalid
    with pytest.raises(a.Stop, match='outside'):
        a.assert_outside_scope(before, after, scope)
