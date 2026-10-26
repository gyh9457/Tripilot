"""Acceptance child only: install isolation BEFORE original app/Worker startup."""
import asyncio
import json
import os
import signal
import time
from contextlib import asynccontextmanager
from pathlib import Path


def emit(event):
    from src.application.operation_context import current_operation
    operation = current_operation()
    value = {'time': time.time(), 'role': os.environ['ACCEPTANCE_ROLE'],
             'operation_id': str(operation.operation_id) if operation else None,
             'run_id': str(operation.run_id) if operation and operation.run_id else None, **event}
    path = Path(os.environ['ACCEPTANCE_DIR']) / (os.environ['ACCEPTANCE_ROLE'] + '-supplier.jsonl')
    # Separate file per process; candidate events contain only bounded, redacted parsed data.
    with path.open('a') as stream:
        os.chmod(path, 0o600)
        stream.write(json.dumps(value, ensure_ascii=False) + '\n')
        stream.flush()
        os.fsync(stream.fileno())


def install_isolation():
    from src.infrastructure.jobs import maintenance, readiness

    async def noop():
        return None

    maintenance.scan_once = noop
    readiness.STATUS_FILE = Path(os.environ['ACCEPTANCE_DIR']) / 'worker-ready.json'


def install_map_boundary():
    from src.infrastructure.llm.mcp_bridge import amap_bridge

    @asynccontextmanager
    async def unavailable():
        emit({'event': 'map_boundary', 'lane': 'fixed_unavailable'})
        yield None

    amap_bridge.open_session = unavailable


def install_task_budget():
    # Acceptance-only admission guard. Original SQL quota/account checks still run
    # unchanged for every admitted call. Failed SQL charges do not refund a slot.
    import fcntl
    from datetime import UTC, datetime

    from evals.travel_knowledge.api_acceptance import CALL_CEILING, atomic_json, require
    from src.application.operation_context import current_operation
    from src.domain.exceptions import PlanningAdmissionError
    from src.infrastructure.model_quota import ModelQuota

    original = ModelQuota.consume
    directory = Path(os.environ['ACCEPTANCE_DIR'])
    run_id = os.environ['ACCEPTANCE_RUN_ID']

    async def consume(self, user_id):
        try:
            operation = current_operation()
            if operation is None:
                raise ValueError('operation required')
            operation_id = str(operation.operation_id)
            with (directory / 'call-budget.lock').open('a') as lock:
                os.chmod(directory / 'call-budget.lock', 0o600)
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                manifest = json.loads((directory / 'manifest.json').read_text())
                path = directory / 'call-budget.json'
                budget = json.loads(path.read_text())
                require(manifest['run_id'] == budget['run_id'] == run_id and
                        manifest['admin_id'] == budget['admin_id'] == str(user_id) and
                        operation_id in manifest['operations'], 'task identity mismatch')
                require(budget['limit'] == CALL_CEILING and 0 <= budget['used'] < CALL_CEILING,
                        'task call ceiling reached')
                require(budget['day'] == datetime.now(UTC).date().isoformat() and
                        time.time() < budget['deadline'], 'task budget expired')
                budget['used'] += 1
                budget['operations'][operation_id] = budget['operations'].get(operation_id, 0) + 1
                atomic_json(path, budget)
        except Exception:  # noqa: BLE001 - No original quota/supplier call on missing, locked or invalid ledger.
            raise PlanningAdmissionError('acceptance_call_budget_exceeded',
                '验收调用预算不可用或已用尽。', http_status=429) from None
        await original(self, user_id)

    ModelQuota.consume = consume


def install_supplier_observation():
    # Wrappers observe actual supplier entry/return; original permit and quota execute first.
    # No model output, retries, billing counters, actor, auth or planner behavior is replaced.
    from src.infrastructure.knowledge import embedding
    from src.infrastructure.llm import client

    def observed(original, kind):
        async def call(*args, **kwargs):
            call_id = os.urandom(12).hex()
            emit({'event': 'supplier_started', 'kind': kind, 'call_id': call_id})
            try:
                result = await original(*args, **kwargs)
            except BaseException as exc:
                emit({'event': 'supplier_ended', 'kind': kind, 'call_id': call_id,
                      'error_type': type(exc).__name__})
                raise
            usage = getattr(result, 'usage', None)
            tokens = {key: getattr(usage, key, None)
                      for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
            emit({'event': 'supplier_succeeded', 'kind': kind, 'call_id': call_id,
                  'tokens': tokens, 'dollar_price': 'unknown'})
            return result
        return call

    client.acompletion = observed(client.acompletion, 'chat')
    embedding.aembedding = observed(embedding.aembedding, 'embedding')


def install_candidate_observation():
    from evals.travel_knowledge.audit import CandidateAudit
    from src.application.model_actor import current_model_actor
    from src.application.operation_context import current_operation
    from src.infrastructure.llm import graph

    original = graph._validate

    async def validate(state):
        audit, before = None, None
        try:
            operation = current_operation()
            manifest = json.loads((Path(os.environ['ACCEPTANCE_DIR']) / 'manifest.json').read_text())
            if (operation is not None and operation.run_id is not None
                    and manifest['run_id'] == os.environ['ACCEPTANCE_RUN_ID']
                    and str(operation.operation_id) in manifest['operations']
                    and manifest['admin_id'] == str(current_model_actor()) == str(state['trip'].user_id)):
                audit = CandidateAudit()  # Invocation-local: concurrent operations never share rounds.
                before = state['plan'].model_dump() if state.get('plan') is not None else None
        except Exception:  # noqa: BLE001, S110 - Missing audit identity/storage cannot affect validation.
            pass

        def record(errors, exception_type=None):
            if audit is None:
                return
            try:
                candidate = state.get('plan')
                audit.record(candidate.model_dump() if candidate is not None else None,
                             errors, stage='graph._validate', input_candidate=before)
                emit({'event': 'candidate_validation', 'attempt': state.get('attempts'),
                      'candidate_missing': candidate is None, 'exception_type': exception_type,
                      'candidate_audit': audit.report()})
            except Exception:  # noqa: BLE001, S110 - Observation cannot change planning or leak exception text.
                pass

        try:
            update = await original(state)
        except BaseException as exc:
            record([{'error_type': type(exc).__name__}], type(exc).__name__)
            raise
        record(update.get('errors', state.get('errors', [])))
        return update

    graph._validate = validate
    graph._GRAPH = graph.build_graph()


def tag_app(app, run_id):
    @app.middleware('http')
    async def task_identity(request, call_next):
        response = await call_next(request)
        response.headers['X-Acceptance-Run'] = run_id
        return response
    return app


async def worker_main():
    from arq.worker import create_worker

    from src.infrastructure.jobs.worker import WorkerSettings
    worker = create_worker(dict(vars(WorkerSettings)))  # Full original class: do not subclass partially.
    loop = asyncio.get_running_loop()
    loop.add_signal_handler(signal.SIGUSR1, worker.handle_sig, signal.SIGUSR1)
    try:
        await worker.async_run()
    except asyncio.CancelledError:
        pass
    finally:
        # Original close waits tasks/finally and invokes original on_shutdown.
        await worker.close()


def main():
    from uuid import UUID

    from evals.travel_knowledge.api_acceptance import TIMEOUTS, require
    UUID(os.environ['ACCEPTANCE_RUN_ID'])
    role = os.environ['ACCEPTANCE_ROLE']
    require(role in {'api', 'worker'}, 'invalid child role')
    require(all(os.environ.get(key) == value for key, value in TIMEOUTS.items()),
            'child timeouts not prepared before imports')
    require(os.environ.get('KNOWLEDGE_ENABLED') == 'true', 'child knowledge lane not enabled')
    directory = Path(os.environ['ACCEPTANCE_DIR'])
    manifest = json.loads((directory / 'manifest.json').read_text())
    require(manifest['run_id'] == os.environ['ACCEPTANCE_RUN_ID'], 'bootstrap run identity mismatch')
    # Config/engine imports occur only after CLI supplied explicit child environment.
    install_isolation()
    install_map_boundary()
    install_task_budget()
    install_supplier_observation()
    install_candidate_observation()
    emit({'event': 'bootstrap_isolation_installed', 'run_id': manifest['run_id']})
    if role == 'api':
        import uvicorn

        from src.presentation.app import create_app
        uvicorn.run(tag_app(create_app(), manifest['run_id']), host='127.0.0.1', port=int(os.environ['ACCEPTANCE_API_PORT']),
                    access_log=False, log_level='warning')
    else:
        asyncio.run(worker_main())


if __name__ == '__main__':
    main()
