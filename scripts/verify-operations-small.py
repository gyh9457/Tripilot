#!/usr/bin/env python3
"""Small real PostgreSQL recovery check; intentionally does not certify application reads."""
import argparse
import importlib.util
import json
import secrets
import signal
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--allow-high-usage', action='store_true')
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('operations_drills', ROOT / 'scripts/verify-operations.py')
    drills = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(drills)
    manifest = json.loads(args.manifest.read_text())
    run_id = secrets.token_hex(6)
    results = ROOT / 'test-results/operations-small' / run_id
    results.mkdir(parents=True)
    summary = {'result': 'failed', 'run_id': run_id, 'scope': 'database-only; no application verification receipt'}
    runs = []
    began = time.monotonic()
    failure = None
    with tempfile.TemporaryDirectory(prefix='tripilot-operations-small-') as directory:
        private = Path(directory).resolve()
        try:
            for kind in ('source', 'restore'):
                run = drills.Run(private / kind, results / kind, run_id, kind, manifest)
                run.deadline = began + 240
                runs.append(run)
                (run.private / 'overlay.yml').write_text('services:\n  migrate:\n    networks: !override [data]\n')
                password = secrets.token_hex(24)
                run.secrets = [password]
                values = {'BACKEND_IMAGE': manifest['images']['backend']['image_id'],
                    'FRONTEND_IMAGE': manifest['images']['frontend']['image_id'],
                    'TRIPILOT_RUNTIME_FILE': str(run.private / 'runtime.env'),
                    'SITE_ADDRESS': 'unused.tripilot.test', 'ACME_EMAIL': 'operator@tripilot.example',
                    'POSTGRES_USER': 'tripilot', 'POSTGRES_DB': 'tripilot', 'POSTGRES_PASSWORD': password,
                    'DATABASE_URL': f'postgresql+asyncpg://tripilot:{password}@db:5432/tripilot',
                    'REDIS_URL': 'redis://redis:6379/0', 'JWT_SECRET': secrets.token_hex(32),
                    'APP_ENV': 'production', 'COOKIE_SECURE': 'true', 'REGISTRATION_ENABLED': 'false',
                    'CORS_ORIGINS': 'https://unused.tripilot.test', 'FRONTEND_URL': 'https://unused.tripilot.test',
                    'LLM_BASE_URL': 'https://unused.tripilot.test/v1', 'LLM_MODEL': 'gpt-4o-mini',
                    'LLM_API_KEY': 'synthetic-unused', 'AMAP_MCP_KEY': 'synthetic-unused',
                    'LITELLM_LOCAL_MODEL_COST_MAP': 'True', 'OTEL_ENABLED': 'false', 'OTEL_METRICS_ENABLED': 'false'}
                runtime = run.private / 'runtime.env'
                runtime.write_text(''.join(f'{key}={value}\n' for key, value in values.items()))
                runtime.chmod(0o600)
                run.dc('config', '--quiet')
                configuration = json.loads(run.dc('--profile', 'operations', 'config', '--format', 'json').stdout)
                for service in ('api', 'worker', 'migrate', 'frontend', 'proxy', 'db', 'redis'):
                    assert configuration['services'][service]['logging'] == {
                        'driver': 'local', 'options': {'max-size': '10m', 'max-file': '3'}}
                del configuration  # Never persist expanded runtime values in the report.
                run.health('db')
            source, target = runs
            source.dc('run', '--rm', '--no-deps', 'migrate', timeout=60)
            source.dc('run', '--rm', '--no-deps', '-T', 'migrate', 'python', '-m',
                'src.infrastructure.cli.accounts', 'create', 'small@tripilot.example', '--password-stdin',
                input='E2e-password-2099!\n', timeout=30)
            source.sql("INSERT INTO conversations(id,user_id,title,created_at,updated_at) SELECT "
                "'00000000-0000-0000-0000-000000000001',id,'ci-synthetic',now(),now() FROM users")
            source.sql("INSERT INTO messages(id,conversation_id,role,content,created_at) VALUES "
                "('00000000-0000-0000-0000-000000000002','00000000-0000-0000-0000-000000000001',"
                "'user','ci-recovery-sentinel',now())")
            operations = source.operations(args.manifest)
            backup = operations.backup(private / 'backups', allow_high_usage=args.allow_high_usage)
            restored = target.operations(args.manifest).restore(backup, source.project)
            query = ("SELECT count(*) FROM messages m JOIN conversations c ON m.conversation_id=c.id "
                     "JOIN users u ON c.user_id=u.id WHERE m.content='ci-recovery-sentinel' "
                     "AND u.email='small@tripilot.example'")
            assert target.sql(query) == source.sql(query) == '1'
            assert restored['heads'] == manifest['migration_heads']
            assert not (backup / 'restore_verified.json').exists()
            try:
                target.operations(args.manifest).restore(backup, source.project)
            except Exception as error:  # noqa: BLE001 - assert exact public error, never emit driver content
                assert type(error).__name__ == 'OperationError' and 'contains application objects' in str(error)
            else:
                raise AssertionError('Nonempty target was accepted')
            summary.update(result='passed', restored_relationships=1, heads=restored['heads'],
                           nonempty_target_rejected=True, source_preserved=True)
        except BaseException as error:  # noqa: BLE001 - failure still requires scoped cleanup
            failure = error
            summary['failure_type'] = type(error).__name__
        finally:
            summary['cleanup'] = True
            for run in reversed(runs):
                try:
                    run.cleanup(seconds=max(.1, min(120, began + 295 - time.monotonic())))
                except Exception as error:  # noqa: BLE001 - attempt other owned projects too
                    failure = failure or error
                    summary['cleanup'] = False
            summary['seconds'] = round(time.monotonic() - began, 3)
            if failure:
                summary['result'] = 'failed'
            (results / 'summary.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary))
    return 1 if failure else 0


if __name__ == '__main__':
    def interrupt(number, _frame):
        raise SystemExit(128 + number)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    raise SystemExit(main())
