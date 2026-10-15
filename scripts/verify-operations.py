#!/usr/bin/env python3
"""Run bounded operations drills in fresh production Compose namespaces."""
import argparse
import hashlib
import importlib.util
import json
import os
import platform
import re
import secrets
import shutil
import signal
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_project(project):
    if not re.fullmatch(r'tripilot-verify-ops-(source|restore)-[0-9a-f]{12}', project):
        raise ValueError('Only fresh operations projects are allowed')


def passed(summary):
    recovery_names = {'R1-isolated-database-application-restore', 'R2-redis-initialization-interrupted-tasks',
                      'R3-private-state-conditional-jwt'}
    fault_names = {'D1-postgresql-unavailable', 'D2-redis-unavailable', 'D3-worker-stopped-api-running',
                   'D4a-llm-timeout', 'D4b-llm-failure', 'D5a-mcp-initialize-failure-fallback',
                   'D5b-mcp-initialize-timeout-boundary'}
    update_names = {'R1-isolated-database-application-restore', 'U1-real-update-startup-failure-and-recovery'}
    required = {'recovery': recovery_names, 'faults': fault_names, 'update': update_names,
        'all': recovery_names | fault_names | update_names | {'R1-fresh-pre-update-protection-point'}}
    items = summary.get('scenarios', [])
    names = [item.get('name') for item in items]
    return bool(summary.get('cleanup') and summary.get('audit') and summary.get('suite') in required
                and set(names) == required[summary['suite']] and len(names) == len(set(names))
                and all(item.get('result') == 'passed' for item in items))


deployment = load('operations_deployment_support', ROOT / 'scripts/verify-deployment.py')


class Run(deployment.Run):
    def __init__(self, private, results, run_id, kind, manifest):
        private.mkdir(mode=0o700)
        results.mkdir(parents=True)
        (private / 'state').mkdir(mode=0o700)
        super().__init__(private, results, 'ops-' + kind + '-' + run_id)
        self.project = 'tripilot-verify-' + self.run_id
        validate_project(self.project)
        self.manifest = manifest
        self.deadline = time.monotonic() + 1800
        self.registered = False
        self.ledger = {}
        self.extra_overlays = []
        self.env['TRIPILOT_PROJECT'] = self.project
        self.env['TRIPILOT_RUNTIME_FILE'] = str(private / 'runtime.env')
        if any(self.resources().values()):
            raise RuntimeError('Disposable project unexpectedly already exists')
        self.registered = True

    def execute(self, command, **kwargs):
        if command[:3] == ['docker', 'run', '--rm'] and '--label' not in command:
            # Includes the reused short-lived certificate helper, so cancellation
            # can still discover it by this run's exact Compose project label.
            command = command[:3] + ['--label', 'com.docker.compose.project=' + self.project] + command[3:]
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError('Operations suite deadline exceeded')
        kwargs['timeout'] = min(kwargs.get('timeout', 120), remaining)
        return super().execute(command, **kwargs)

    def resources(self):
        result = {}
        for kind, command in (('containers', ['ps', '-aq']), ('volumes', ['volume', 'ls', '-q']),
                              ('networks', ['network', 'ls', '-q'])):
            value = self.execute(['docker', *command, '--filter',
                'label=com.docker.compose.project=' + self.project]).stdout.split()
            result[kind] = value
        return result

    def record_resources(self):
        self.ledger = self.resources()
        (self.results / 'resources.json').write_text(json.dumps({
            'project': self.project, 'resources': self.ledger}, indent=2))

    def audit(self):
        # Supplier files are private in this runner. The shared deployment audit
        # looks in public results, so explicitly check this relocated deny journal.
        journal = self.private / 'supplier-results/network-violations.jsonl'
        denied = bool(journal.exists() and journal.stat().st_size)
        (self.results / 'supplier-network-audit.json').write_text(json.dumps({'violations': denied}))
        super().audit()
        if denied:
            raise RuntimeError('Private supplier DNS or HTTP recorded unexpected outbound traffic')

    def cleanup(self, *, seconds=120):
        if not self.registered:
            return
        self.deadline = time.monotonic() + seconds
        self.record_resources()
        for kind, listing in self.ledger.items():
            for identity in listing:
                object_kind = {'containers': 'container', 'volumes': 'volume', 'networks': 'network'}[kind]
                label = self.execute(['docker', object_kind, 'inspect', '--format',
                    '{{index .Labels "com.docker.compose.project"}}' if kind != 'containers'
                    else '{{index .Config.Labels "com.docker.compose.project"}}', identity]).stdout.strip()
                if label != self.project:
                    raise RuntimeError('Cleanup found an unowned resource')
        # Stop together so removing a dependency does not provoke restarts in
        # still-running application containers. Every ID was checked above.
        containers = self.ledger['containers']
        if containers:
            self.execute(['docker', 'stop', '--time', '10', *containers], timeout=30)
            self.execute(['docker', 'rm', *containers], timeout=20)
        for kind in ('volumes', 'networks'):
            if self.ledger[kind]:
                self.execute(['docker', kind[:-1], 'rm', *self.ledger[kind]], timeout=20)
        if any(self.resources().values()):
            raise RuntimeError('Owned resources remain after cleanup')
        (self.results / 'cleanup.json').write_text(json.dumps({'project': self.project, 'complete': True}))

    def client(self, **body):
        output = self.dc('exec', '-T', 'browser-guard', 'python', '-m',
            'tests.operations_support.client', input=json.dumps(body), timeout=15).stdout
        return json.loads(output.strip().splitlines()[-1])

    def request(self, path, method='GET', data=None, status=200, **kwargs):
        value = self.client(action='request', path=path, method=method, data=data, **kwargs)
        if value['status'] != status:
            raise AssertionError(f'Unexpected status for {path}: {value["status"]}, expected {status}')
        return value['data']

    def sql(self, query):
        return self.dc('exec', '-T', 'db', 'psql', '-X', '-v', 'ON_ERROR_STOP=1',
            '-U', 'tripilot', '-d', 'tripilot', '-Atc', query, timeout=15).stdout.strip()

    def wait(self, function, *, seconds=45):
        deadline = time.monotonic() + seconds
        while True:
            value = function()
            if value:
                return value
            if time.monotonic() > deadline:
                raise TimeoutError('Scenario state did not reach its assertion deadline')
            time.sleep(.25)

    def control(self, path, data=None):
        return self.request('/control/' + path, 'POST', data)

    def reset_supplier(self):
        self.wait(lambda: not any(v['current'] for v in
            self.request('/control/concurrency')['counters'].values()), seconds=35)
        self.control('reset', {'scenario': 'success'})
        self.control('release')

    def generate(self, *, wait=True, account='success'):
        # Respect the unchanged fixed-window policy. Only read this run's keys;
        # never clear rate limits or raise production limits to speed up drills.
        user_id = self.sql("SELECT id FROM users WHERE email='" + account + "@tripilot.example'")
        limits = json.loads(self.dc('exec', '-T', 'api', 'python', '-c',
            'import json;from src.infrastructure.config import settings;'
            'print(json.dumps([settings.paid_user_per_minute,settings.paid_ip_per_minute]))').stdout)
        keys = ['tripilot:rate:paid-user:' + hashlib.sha256(user_id.encode()).hexdigest(),
                'tripilot:rate:paid-ip:' + hashlib.sha256(f'172.{self.subnet}.240.3'.encode()).hexdigest()]
        script = ("local retry=0; for i,key in ipairs(KEYS) do local count=tonumber(redis.call('GET',key) or '0'); "
                  "if count+3>tonumber(ARGV[i]) then retry=math.max(retry,redis.call('TTL',key),1) end end; return retry")
        delay = int(self.dc('exec', '-T', 'redis', 'redis-cli', '--raw', 'EVAL', script,
            '2', *keys, *map(str, limits)).stdout.strip())
        if delay:
            if delay > 60:
                raise AssertionError('Unexpected rate-limit window')
            time.sleep(delay + .1)
        conversation = self.request('/api/v1/conversations', 'POST', {}, status=201, account=account)['id']
        for text in ('想去厦门玩两天，两人同行，喜欢文化', '2099-05-01 到 2099-05-02', '没问题，开始安排吧'):
            operation = str(uuid4())
            result = self.request('/api/v1/conversations/' + conversation + '/turns', 'POST',
                {'message_id': operation, 'text': text}, account=account)
        info = {'conversation': conversation, 'trip': result['trip']['id'], 'operation': operation}
        if wait:
            terminal = self.terminal(operation, account=account)
            if terminal['state'] != 'succeeded':
                raise AssertionError('Expected successful synthetic generation: ' + terminal['state'])
        return info

    def terminal(self, operation, *, account='success'):
        def read():
            value = self.request('/api/v1/operations/' + operation, account=account)
            return value if value['state'] in ('succeeded', 'failed', 'timed_out', 'interrupted') else None
        return self.wait(read, seconds=50)

    def capacity(self):
        return json.loads(self.sql("SELECT json_build_object('active',(SELECT count(*) FROM planning_operations "
            "WHERE state IN ('reserved','dispatch_pending','queued','running','suspect')),'permits',"
            "(SELECT count(*) FROM planning_external_permits))"))

    def assert_released(self):
        self.wait(lambda: self.capacity() == {'active': 0, 'permits': 0}, seconds=20)

    def persistent_digest(self):
        result = {}
        for table, order in (('users', 'id'), ('conversations', 'id'), ('messages', 'id'),
                             ('trips', 'id'), ('days', 'id'), ('trip_items', 'id'),
                             ('model_daily_quotas', 'day,scope'), ('planning_operations', 'operation_id'),
                             ('planning_runs', 'run_id')):
            raw = self.sql(f"SELECT COALESCE(json_agg(t ORDER BY {order})::text,'[]') FROM {table} t")
            result[table] = hashlib.sha256(raw.encode()).hexdigest()
        return result

    def read_saved(self, saved):
        before = self.supplier_records()['calls']
        trip = self.request('/api/v1/trips/' + saved['trip'])
        detail = self.request('/api/v1/conversations/' + saved['conversation'])
        assert trip['status'] == 'GENERATED' and len(trip['days']) == 2
        assert all(day['items'] for day in trip['days']) and len(detail['messages']) >= 6
        self.request('/api/v1/trips/' + saved['trip'])
        assert self.supplier_records()['calls'] == before, 'Reading regenerated data'
        assert self.client(action='login', account='failure')['status'] == 200
        self.request('/api/v1/trips/' + saved['trip'], status=404, account='failure')
        return {'trip': saved['trip'], 'days': 2, 'relations': True, 'application_read': True,
                'no_regeneration': True, 'ownership_enforced': True}

    def operations(self, manifest_path):
        module = load('tripilot_operations', ROOT / 'scripts/operations.py')
        return module.Operations(self.project, self.private / 'runtime.env', manifest_path,
            [ROOT / 'deploy/compose.production.yml', self.private / 'overlay.yml', *self.extra_overlays])


def configure(run, helper, subnet, manifest_path):
    run.subnet = subnet
    run.manifest_path = manifest_path
    deployment.certificates(run, helper)
    deployment.overlay(run, helper, helper, subnet, deployment.available_ports())
    overlay = run.private / 'overlay.yml'
    text = overlay.read_text().replace('  browser-guard:\n', '  browser-guard:\n    volumes:\n'
        f'      - {run.private}/state:/state\n      - {run.private}/certs:/certs:ro\n')
    # Keep private control/session data away from public diagnostic attachments.
    text = text.replace(f'      - {run.results}:/results', f'      - {run.private}/supplier-results:/results')
    api_start, api_end = text.index('  api-guard:\n'), text.index('  worker-guard:\n')
    section = text[api_start:api_end].replace('fixture:443', f'fixture:443,172.{subnet}.240.2:443')
    # overlay() already uses the fixture's literal IP in the firewall allowlist.
    section = section.replace(f'172.{subnet}.241.10:443',
                              f'172.{subnet}.241.10:443,172.{subnet}.240.2:443')
    text = text[:api_start] + section + text[api_end:]
    # Exercise the new CLI against the clean baseline application without calling
    # an uncommitted image a clean release. Only this CLI source is test-mounted.
    ca_mount = f'      - {run.private}/certs/ca.pem:/certs/ca.pem:ro'
    cli = ROOT / 'backend/src/infrastructure/cli/diagnose.py'
    text = text.replace(ca_mount, ca_mount + f'\n      - {cli}:/app/src/infrastructure/cli/diagnose.py:ro')
    diagnostics = ROOT / 'backend/src/infrastructure/observability/diagnostics.py'
    text = text.replace(ca_mount, ca_mount +
        f'\n      - {diagnostics}:/app/src/infrastructure/observability/diagnostics.py:ro')
    (run.private / 'supplier-results').mkdir(mode=0o700)
    overlay.write_text(text)
    password, jwt = secrets.token_hex(24), secrets.token_hex(32)
    run.secrets = [password, jwt, 'operations-fake-only', 'E2e-password-2099!']
    values = {'BACKEND_IMAGE': run.manifest['images']['backend']['image_id'],
        'FRONTEND_IMAGE': run.manifest['images']['frontend']['image_id'],
        'TRIPILOT_RUNTIME_FILE': str(run.private / 'runtime.env'), 'SITE_ADDRESS': 'tripilot.test',
        'ACME_EMAIL': 'operator@tripilot.example', 'PROXY_IP': f'172.{subnet}.240.2',
        'PROXY_SUBNET': f'172.{subnet}.240.0/28', 'POSTGRES_USER': 'tripilot', 'POSTGRES_DB': 'tripilot',
        'POSTGRES_PASSWORD': password, 'DATABASE_URL': f'postgresql+asyncpg://tripilot:{password}@db:5432/tripilot',
        'REDIS_URL': 'redis://redis:6379/0', 'APP_ENV': 'production', 'COOKIE_SECURE': 'true',
        'REGISTRATION_ENABLED': 'false', 'JWT_SECRET': jwt, 'CORS_ORIGINS': 'https://tripilot.test',
        'FRONTEND_URL': 'https://tripilot.test', 'LLM_BASE_URL': 'https://llm.tripilot.test/v1',
        'LLM_MODEL': 'gpt-4o-mini', 'LLM_API_KEY': 'operations-fake-only', 'AMAP_MCP_KEY': 'operations-fake-only',
        'OTEL_ENABLED': 'false', 'OTEL_METRICS_ENABLED': 'false', 'LITELLM_LOCAL_MODEL_COST_MAP': 'True',
        'PLANNING_QUEUE_TIMEOUT_SECONDS': '30', 'PLANNING_JOB_TIMEOUT_SECONDS': '20',
        'PLANNING_PARSE_TIMEOUT_SECONDS': '15', 'MODEL_TIMEOUT_SECONDS': '5',
        'PLANNING_SCAN_INTERVAL_SECONDS': '1', 'PLANNING_CLEANUP_GRACE_SECONDS': '3'}
    runtime = run.private / 'runtime.env'
    runtime.write_text(''.join(f'{key}={value}\n' for key, value in values.items()))
    runtime.chmod(0o600)
    run.dc('config', '--quiet')
    run.record_resources()


def start(run, *, initialize=True):
    run.health('db', 'redis', 'fixture')
    run.health('api-guard', 'worker-guard', 'frontend-guard')
    if initialize:
        run.dc('run', '--rm', '--no-deps', 'migrate', timeout=180)
        for email in ('success@tripilot.example', 'failure@tripilot.example'):
            run.dc('run', '--rm', '--no-deps', '-T', 'migrate', 'python', '-m',
                'src.infrastructure.cli.accounts', 'create', email, '--password-stdin',
                input='E2e-password-2099!\n')
    run.health('api', 'worker', 'frontend', 'proxy-guard', 'browser-guard', 'proxy')
    run.dc('exec', '-T', 'proxy', 'caddy', 'reload', '--config', '/etc/caddy/Caddyfile')
    assert run.client(action='login')['status'] == 200
    for service in ('proxy', 'frontend', 'api', 'worker', 'db', 'redis'):
        identity = run.dc('ps', '-q', service).stdout.strip()
        logging = json.loads(run.execute(['docker', 'inspect', '--format',
            '{{json .HostConfig.LogConfig}}', identity]).stdout)
        assert logging['Type'] == 'local' and logging['Config']['max-size'] == '10m'
        assert logging['Config']['max-file'] == '3'
    run.record_resources()


def scenario(summary, name, function, *, timeout=None):
    began = time.monotonic()
    record = {'name': name, 'result': 'failed', 'started_at': datetime.now(timezone.utc).isoformat()}
    summary['scenarios'].append(record)
    timeout = timeout or (600 if name.startswith('R1') else 900 if name.startswith('U1') else 180)
    previous = signal.getsignal(signal.SIGALRM)

    def expired(_number, _frame):
        raise TimeoutError('Scenario exceeded its execution budget')

    signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        record['evidence'] = function()
        record['result'] = 'passed'
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)
        record['seconds'] = round(time.monotonic() - began, 3)
        record['finished_at'] = datetime.now(timezone.utc).isoformat()


def stopped(run, *services):
    run.dc('stop', '--timeout', '25', *services, timeout=60)
    assert not run.dc('ps', '-q', '--status', 'running', *services).stdout.strip(), 'Owner still running'


def reconcile(run):
    assert not run.dc('ps', '-q', '--status', 'running', 'api', 'worker').stdout.strip()
    run.dc('run', '--rm', '--no-deps', 'migrate', 'python', '-m',
           'src.infrastructure.jobs.reconcile', '--all', '--confirmed-stopped', timeout=30)


def recovery(source, private, results, helper, manifest_path, runs, saved):
    began = time.monotonic()
    stopped(source, 'worker')
    pending = source.generate(wait=False)
    stopped(source, 'api')
    before = source.persistent_digest()
    operations = source.operations(manifest_path)
    backup_began = time.monotonic()
    backup = operations.backup(private / 'backups', allow_high_usage=True)
    backup_seconds = time.monotonic() - backup_began
    protection = json.loads((backup / 'manifest.json').read_text())
    marker = str(uuid4())
    source.sql("INSERT INTO conversations(id,user_id,title,created_at,updated_at) SELECT '" + marker
        + "',id,'after-backup-marker',now(),now() FROM users WHERE email='failure@tripilot.example'")
    source_after = source.persistent_digest()
    target_id = secrets.token_hex(6)
    target = Run(private / ('restore-' + target_id), results / ('restore-' + target_id), target_id,
        'restore', source.manifest)
    runs.append(target)
    configure(target, helper, source.subnet + 1, manifest_path)
    target.health('db')
    restore_began = time.monotonic()
    restored = target.operations(manifest_path).restore(backup, source.project)
    database_restore_seconds = time.monotonic() - restore_began
    assert target.persistent_digest() == before, 'Restored records or relationships differ'
    assert target.sql("SELECT count(*) FROM conversations WHERE id='" + marker + "'") == '0'
    assert source.sql("SELECT count(*) FROM conversations WHERE id='" + marker + "'") == '1'
    assert source.persistent_digest() == source_after, 'Restoration changed source data'
    target.health('redis', 'fixture', 'api-guard', 'worker-guard', 'frontend-guard')
    reconcile(target)
    start(target, initialize=False)
    reads = target.read_saved(saved)
    application_recovery_seconds = time.monotonic() - restore_began
    operation = target.request('/api/v1/operations/' + pending['operation'])
    assert operation['state'] == 'interrupted'
    target.assert_released()
    # Explicit positive and negative evidence, not pg_restore's exit code.
    receipt = operations.verify_backup(backup, restored, {
        'relationships': True, 'application_read': True, 'authorization': True,
        'zero_external_calls': True, 'source_unchanged': True})
    operations.pin(backup, 'operations-update-protection')
    assert operations.preflight(backup)['usable']
    # Fresh work is checked separately from reading restored data.
    target.reset_supplier()
    target.generate()
    target.assert_released()
    target.audit()
    target.cleanup()
    runs.remove(target)
    reconcile(source)
    source.health('api', 'worker')
    source.reset_supplier()
    source.protection = backup
    source.restore_result = restored
    assert time.monotonic() - began < 600
    return {**reads, 'protection_point': receipt['backup_id'], 'pending_interrupted': True,
        'source_preserved': True, 'database_table_digests_match': True, 'new_work_consumed': True,
        'high_disk_usage_override': True, 'restore_seconds': round(time.monotonic() - began, 3),
        'backup_seconds': round(backup_seconds, 3), 'archive_bytes': protection['archive_bytes'],
        'database_restore_seconds': round(database_restore_seconds, 3),
        'application_recovery_seconds': round(application_recovery_seconds, 3),
        'protection_started_at': protection['started_at'], 'protection_finished_at': protection['finished_at'],
        'restore_verified_at': receipt['verified_at'], 'post_backup_marker_only_in_source': True,
        'timing_scope': 'tiny synthetic same-host data; no incident detection, human decision or off-host transfer'}


def redis_reset(run, saved):
    run.reset_supplier()
    run.control('configure', {'operations': {'llm.generation_tools': {'block': True}}})
    running = run.generate(wait=False)
    run.wait(lambda: run.request('/api/v1/operations/' + running['operation'])['state'] == 'running')
    worker = run.dc('ps', '-q', 'worker').stdout.strip()
    run.execute(['docker', 'kill', worker], timeout=15)
    run.dc('stop', '--timeout', '1', 'worker', timeout=15)
    assert run.client(action='login', account='failure')['status'] == 200
    queued = run.generate(wait=False, account='failure')
    stopped(run, 'api', 'worker')
    quotas = run.sql("SELECT json_agg(q ORDER BY day,scope) FROM model_daily_quotas q")
    run.dc('stop', 'redis')
    run.dc('rm', '-f', 'redis')
    overlay = run.private / 'redis-reset.yml'
    overlay.write_text('services:\n  redis:\n    volumes: !override\n'
        '      - redis_reinitialized:/data\nvolumes:\n  redis_reinitialized: {}\n')
    run.extra_overlays.append(overlay)
    run.command.extend(['-f', str(overlay)])
    run.health('redis')
    reconcile(run)
    run.assert_released()
    assert run.sql("SELECT json_agg(q ORDER BY day,scope) FROM model_daily_quotas q") == quotas
    run.health('api', 'worker')
    states = [run.request('/api/v1/operations/' + running['operation'])['state'],
              run.request('/api/v1/operations/' + queued['operation'], account='failure')['state']]
    assert states == ['interrupted', 'interrupted'], 'Reset operation states: ' + str(states)
    for item in (running, queued):
        assert run.sql("SELECT count(*) FROM messages WHERE conversation_id='" + item['conversation']
            + "' AND type='generation_failed'") == '1', 'Expected one interrupted failure message'
    run.control('release')
    run.reset_supplier()
    run.read_saved(saved)
    run.generate()
    run.assert_released()
    return {'queued_and_killed_owner_interrupted': True, 'single_failure_messages': True,
            'quota_retained': True, 'new_work_consumed': True, 'old_redis_volume_preserved': True}


def probes(run):
    script = """import json,urllib.request,urllib.error
out={}
for name,path in [('live',''),('ready','/ready')]:
 try:
  with urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health'+path,timeout=5) as r:out[name]=r.status
 except urllib.error.HTTPError as e:out[name]=e.code
print(json.dumps(out))
"""
    return json.loads(run.dc('exec', '-T', 'api', 'python', '-c', script, timeout=15).stdout)


def private_state(run, saved):
    # Keep the key for the ordinary restart branch: existing cookies still work.
    stopped(run, 'api', 'worker')
    before = run.persistent_digest()
    retained = {}
    for service in ('db', 'redis'):
        identity = run.dc('ps', '-aq', service).stdout.strip()
        template = '{{range .Mounts}}{{if eq .Type "volume"}}{{.Name}}{{end}}{{end}}'
        volume = run.execute(['docker', 'inspect', '--format', template, identity]).stdout.strip()
        created = run.execute(['docker', 'volume', 'inspect', '--format', '{{.CreatedAt}}', volume]).stdout.strip()
        run.dc('stop', '--timeout', '10', service)
        run.dc('up', '-d', '--no-deps', '--force-recreate', '--wait', '--wait-timeout', '120', service,
            name='retained-volume-recreate-' + service)
        replacement = run.dc('ps', '-aq', service).stdout.strip()
        assert replacement != identity
        assert run.execute(['docker', 'inspect', '--format', template, replacement]).stdout.strip() == volume
        assert run.execute(['docker', 'volume', 'inspect', '--format', '{{.CreatedAt}}', volume]).stdout.strip() == created
        retained[service] = True
    assert run.persistent_digest() == before, 'Normal container recreation changed data or quota'
    run.dc('up', '-d', '--no-deps', '--force-recreate', 'api', 'worker')
    run.health('api', 'worker')
    run.request('/api/v1/trips/' + saved['trip'])
    run.request('/api/v1/auth/refresh', 'POST', {})
    runtime = run.private / 'runtime.env'
    new_key = secrets.token_hex(32)
    run.secrets.append(new_key)
    runtime.write_text(re.sub(r'^JWT_SECRET=.*$', 'JWT_SECRET=' + new_key, runtime.read_text(), flags=re.MULTILINE))
    # This explicit synthetic rotation models the operator's compromised/uncertain branch.
    stopped(run, 'api', 'worker')
    run.dc('up', '-d', '--no-deps', '--force-recreate', 'api', 'worker')
    run.health('api', 'worker')
    run.request('/api/v1/trips/' + saved['trip'], status=401)
    run.request('/api/v1/auth/refresh', 'POST', {}, status=401)
    assert run.client(action='login')['status'] == 200
    run.read_saved(saved)
    run.dc('exec', '-T', 'proxy', 'sh', '-ec',
        'mkdir -p /data/operations-certs; cp /certs/server.pem /certs/server.key /data/operations-certs/')
    proxy_image = run.dc('images', '-q', 'proxy').stdout.strip()

    def volumes():
        identity = run.dc('ps', '-aq', 'proxy').stdout.strip()
        mounts = json.loads(run.execute(['docker', 'inspect', '--format', '{{json .Mounts}}', identity]).stdout)
        result = {item['Destination']: item['Name'] for item in mounts if item['Type'] == 'volume'}
        for volume in result.values():
            label = run.execute(['docker', 'volume', 'inspect', '--format',
                '{{index .Labels "com.docker.compose.project"}}', volume]).stdout.strip()
            assert label == run.project
        return result

    original = volumes()
    # Export the stopped proxy's active resume state as well as certificate data.
    stopped(run, 'api', 'worker', 'proxy')
    archive = run.private / 'proxy-archive'
    archive.mkdir(mode=0o700)

    def transfer(volume, filename, restore=False):
        script = ('tar -xzf /ops/' + filename + ' -C /volume' if restore else
                  'umask 077; tar -czf /ops/' + filename + ' -C /volume .')
        run.execute(['docker', 'run', '--rm', '--network', 'none', '--user', '0', '--label',
            'com.docker.compose.project=' + run.project, '-v', volume + ':/volume' + ('' if restore else ':ro'),
            '-v', str(archive) + ':/ops' + (':ro' if restore else ''), proxy_image, 'sh', '-ec', script], timeout=30)

    for destination, filename in (('/data', 'data.tgz'), ('/config', 'config.tgz')):
        transfer(original[destination], filename)
        (archive / filename).chmod(0o600)
    for filename in ('Caddyfile', 'Caddyfile.maintenance'):
        path = run.private / filename
        path.write_text(path.read_text().replace('/certs/server.', '/data/operations-certs/server.'))
    run.dc('rm', '-f', 'proxy')
    overlay = run.private / 'proxy-restored.yml'
    overlay.write_text('services:\n  proxy:\n    command: [caddy, run, --config, '
        '/etc/caddy/Caddyfile.maintenance, --adapter, caddyfile]\n    volumes: !override\n'
        f'      - {run.private}/Caddyfile:/etc/caddy/Caddyfile:ro\n'
        f'      - {run.private}/Caddyfile.maintenance:/etc/caddy/Caddyfile.maintenance:ro\n'
        '      - proxy_data_restored:/data\n      - proxy_config_restored:/config\n'
        'volumes:\n  proxy_data_restored: {}\n  proxy_config_restored: {}\n')
    run.extra_overlays.append(overlay)
    run.command.extend(['-f', str(overlay)])
    # create has no --no-deps flag. Existing dependency containers stay stopped;
    # --no-recreate protects them while only the removed proxy is created.
    run.dc('create', '--no-recreate', 'proxy', name='proxy-restored-create')
    restored = volumes()
    assert set(restored.values()).isdisjoint(original.values())
    for destination, filename in (('/data', 'data.tgz'), ('/config', 'config.tgz')):
        transfer(restored[destination], filename, restore=True)
    run.health('proxy')
    assert run.client(action='request', path='/api/v1/health')['status'] == 503
    run.health('api', 'worker')
    run.dc('exec', '-T', 'proxy', 'caddy', 'reload', '--config', '/etc/caddy/Caddyfile')
    run.read_saved(saved)
    run.record_resources()
    return {'retained_key_keeps_session': True, 'explicit_rotation_invalidates_access_and_refresh': True,
        'new_login_works': True, 'stopped_proxy_volumes_restored_into_new_volumes': True,
        'restored_synthetic_certificate_https': True, 'active_resume_did_not_bypass_maintenance': True,
        'old_volumes_retained': True, 'database_and_redis_containers_recreated_retaining_volumes': retained,
        'normal_recreation_data_and_quota_unchanged': True}


def dependency_fault(run, service, saved):
    pending = None
    if service == 'redis':
        run.reset_supplier()
        run.control('configure', {'operations': {'llm.generation_tools': {'block': True}}})
        pending = run.generate(wait=False)
        run.wait(lambda: run.request('/api/v1/operations/' + pending['operation'])['state'] == 'running')
        run.wait(lambda: any(item['operation'] == 'llm.generation_tools' and item['event'] == 'start'
            for item in run.request('/control/concurrency')['journal']))
    quota_before = int(run.sql('SELECT COALESCE(sum(used),0) FROM model_daily_quotas'))
    before = run.supplier_records()['calls']
    run.dc('stop', '--timeout', '5', service, timeout=30)
    try:
        signals = probes(run)
        assert signals == {'live': 200, 'ready': 503}
        diagnosis = run.operations(run.manifest_path).diagnose()
        checks = {item['component']: item for item in diagnosis['checks']}
        expected = 'postgres' if service == 'db' else 'redis'
        other = 'redis' if service == 'db' else 'postgres'
        assert checks[expected]['status'] == 'failed' and checks[other]['status'] == 'ok'
        result = run.client(action='request', path='/api/v1/trips/parse', method='POST',
            operation_id=str(uuid4()), data={'text': '想去厦门玩两天，两人同行，喜欢文化'})
        assert result['status'] == 503, 'Dependency fault was not a safe unavailable response'
        calls = run.supplier_records()['calls']
        if pending:
            # In-flight generation may legitimately enter fallback; only the
            # rejected new parse request must add no requirement-model call.
            requirement_calls = lambda records: [item for item in records if item.get('stage', '').startswith('requirement_')]
            assert requirement_calls(calls) == requirement_calls(before)
        else:
            assert calls == before
        worker = run.dc('exec', '-T', 'worker', 'python', '-m',
            'src.infrastructure.jobs.readiness', check=False, timeout=10)
        assert worker.returncode != 0
        stream = run.client(action='stream', path='/api/v1/trips/' + pending['trip'] + '/stream') if pending else None
        if stream:
            assert stream['status'] in (200, 503)
    finally:
        run.health(service)
        run.health('api', 'worker')
        if pending:
            run.control('release')
    old_state = run.terminal(pending['operation'])['state'] if pending else 'no_inflight_work'
    assert int(run.sql('SELECT COALESCE(sum(used),0) FROM model_daily_quotas')) >= quota_before
    assert probes(run) == {'live': 200, 'ready': 200}
    run.read_saved(saved)
    run.reset_supplier()
    run.generate()
    run.assert_released()
    return {'injection': service + '-stopped-original-volume-retained', 'signals': signals,
        'diagnostic_statuses': {key: value['status'] for key, value in checks.items()},
        'user_status': result['status'], 'new_paid_request_rejected': True,
        'no_supplier_calls_during_fault': None if pending else True,
        'saved_data_retained': True, 'new_work_consumed': True, 'old_operation_state': old_state,
        'stream_observation': stream, 'quota_not_reset': True}


def worker_fault(run):
    stopped(run, 'worker')
    try:
        assert probes(run) == {'live': 200, 'ready': 200}
        diagnosis = run.operations(run.manifest_path).diagnose()
        checks = {item['component']: item for item in diagnosis['checks']}
        assert checks['worker']['status'] == 'failed'
        assert checks['postgres']['status'] == checks['redis']['status'] == 'ok'
        run.reset_supplier()
        pending = run.generate(wait=False)
        value = run.terminal(pending['operation'])
        assert value['state'] == 'timed_out'
        assert not any(item['stage'].startswith('generation_') for item in run.supplier_records()['calls']
            if item['kind'] == 'llm')
        run.assert_released()
        calls = run.supplier_records()['calls']
    finally:
        run.health('worker')
    time.sleep(2)
    assert run.supplier_records()['calls'] == calls, 'Expired job executed after Worker returned'
    run.reset_supplier()
    run.generate()
    return {'api_live_and_ready': True, 'worker_stopped': True, 'queued_timed_out': True,
            'late_job_skipped': True, 'new_work_consumed': True, 'diagnostic_worker_status': checks['worker']['status']}


def supplier_fault(run, operation, outcome):
    run.reset_supplier()
    before_quota = int(run.sql('SELECT COALESCE(sum(used),0) FROM model_daily_quotas'))
    config = {'outcome': outcome}
    injection = {operation: config}
    if operation.startswith('llm.'):
        injection['llm.generation_fallback'] = config
    run.control('configure', {'operations': injection})
    try:
        saved = run.generate(wait=False)
        value = run.terminal(saved['operation'])
        if operation.startswith('llm.'):
            assert value['state'] in ('failed', 'timed_out')
            assert run.request('/api/v1/trips/' + saved['trip'])['status'] == 'PLANNING'
            assert run.sql("SELECT count(*) FROM messages WHERE conversation_id='" + saved['conversation']
                + "' AND type='generation_failed'") == '1', 'Expected one failed generation message'
        elif outcome == 'http500':
            assert value['state'] == 'succeeded', 'Controlled MCP failure fallback did not finish valid output'
        else:
            assert value['state'] in ('succeeded', 'failed', 'timed_out'), 'MCP timeout did not reach a bounded terminal'
            if value['state'] != 'succeeded':
                assert run.request('/api/v1/trips/' + saved['trip'])['status'] == 'PLANNING'
                assert run.sql("SELECT count(*) FROM messages WHERE conversation_id='" + saved['conversation']
                    + "' AND type='generation_failed'") == '1'
        run.assert_released()
        assert probes(run) == {'live': 200, 'ready': 200}
        controls = run.request('/control/concurrency')
        assert any(item['operation'] == operation and item['event'] == 'start' for item in controls['journal'])
        assert int(run.sql('SELECT COALESCE(sum(used),0) FROM model_daily_quotas')) > before_quota
    finally:
        run.control('release')
        run.reset_supplier()
    assert probes(run) == {'live': 200, 'ready': 200}
    run.generate()
    run.assert_released()
    if operation.startswith('mcp.'):
        assert any(item['kind'] == 'mcp' for item in run.supplier_records()['calls'])
    return {'injection': operation + ':' + outcome, 'terminal': value['state'],
        'quota_not_refunded': True, 'capacity_released': True, 'new_work_consumed': True,
        'supplier_failure_not_inferred_from_readiness': True}


def faults(run, summary, saved):
    scenario(summary, 'D1-postgresql-unavailable', lambda: dependency_fault(run, 'db', saved))
    scenario(summary, 'D2-redis-unavailable', lambda: dependency_fault(run, 'redis', saved))
    scenario(summary, 'D3-worker-stopped-api-running', lambda: worker_fault(run))
    scenario(summary, 'D4a-llm-timeout', lambda: supplier_fault(run, 'llm.generation_tools', 'timeout'))
    scenario(summary, 'D4b-llm-failure', lambda: supplier_fault(run, 'llm.generation_tools', 'http500'))
    scenario(summary, 'D5a-mcp-initialize-failure-fallback', lambda: supplier_fault(run, 'mcp.initialize', 'http500'))
    scenario(summary, 'D5b-mcp-initialize-timeout-boundary', lambda: supplier_fault(run, 'mcp.initialize', 'timeout'))


def update_failure(run, manifest_path, private, saved):
    if run.manifest['dirty']:
        raise ValueError('Real update drill requires a genuinely clean baseline release')
    operations = run.operations(manifest_path)
    preflight = operations.preflight(run.protection)
    wrapper_dir = private / 'docker-adapter'
    wrapper_dir.mkdir(mode=0o700)
    wrapper = wrapper_dir / 'docker'
    wrapper.write_text('#!' + sys.executable + '\n' +
        (ROOT / 'backend/tests/operations_support/deploy_adapter.py').read_text().split('\n', 1)[1])
    wrapper.chmod(0o700)
    fault = run.private / 'failed-candidate.yml'
    fault.write_text('services:\n  worker:\n    restart: "no"\n'
        '    command: [python, -c, "raise SystemExit(78)"]\n')
    base_overlays = [str(run.private / 'overlay.yml'), *map(str, run.extra_overlays)]
    previous_env = run.env
    adapter_env = {**run.env, 'PATH': str(wrapper_dir) + os.pathsep + run.env['PATH'],
        'OPS_REAL_DOCKER': shutil.which('docker'), 'OPS_PROJECT': run.project,
        'OPS_IMAGES': json.dumps([image['image_id'] for image in run.manifest['images'].values()]),
        'OPS_OVERLAYS': json.dumps([*base_overlays, str(fault)])}
    command = [sys.executable, str(ROOT / 'scripts/deploy.py'), 'update', '--release',
        str(manifest_path.resolve()), '--url', 'https://tripilot.test', '--data-protection-confirmed']
    try:
        run.wait(lambda: run.sql("SELECT count(*) FROM planning_runs WHERE state IN "
            "('succeeded','failed','timed_out','interrupted') AND NOT queue_cleaned") == '0')
        before = run.persistent_digest()
        run.env = adapter_env
        failed = run.execute(command, check=False, timeout=400, name='expected-update-failure')
        run.env = previous_env
        assert failed.returncode != 0 and 'update: complete' not in failed.stdout, 'Update unexpectedly succeeded'
        # Query the real reverse proxy, without reading private env or certificate material.
        assert run.client(action='request', path='/api/v1/health')['status'] == 503, 'Failed candidate did not reach maintenance'
        worker = run.dc('ps', '-aq', 'worker').stdout.strip()
        exit_code = run.execute(['docker', 'inspect', '--format', '{{.State.ExitCode}}', worker]).stdout.strip()
        assert exit_code == '78', 'Expected injected Worker exit 78, observed ' + exit_code
        stopped(run, 'api', 'worker', 'frontend')
        assert run.persistent_digest() == before, 'Failed candidate changed existing data'
        run.env = {**adapter_env, 'OPS_OVERLAYS': json.dumps(base_overlays)}
        restored = run.execute(command, timeout=400, name='update-recovery')
        assert restored.returncode == 0 and 'update: complete' in restored.stdout
    finally:
        run.env = previous_env
    assert run.client(action='login')['status'] == 200
    run.read_saved(saved)
    deployment.migration_heads(run, run.manifest['migration_heads'])
    run.reset_supplier()
    run.generate()
    operations.accept_update(run.protection, 'synthetic-U1-accepted-after-application-read')
    return {'failure_nonzero': True, 'maintenance_503': True, 'data_preserved': True,
        'restored_release': run.manifest['revision'], 'restored_heads': run.manifest['migration_heads'],
        'protection_point': preflight['backup_id'], 'application_read': True, 'new_work_consumed': True,
        'scope': 'same-release candidate startup failure; not cross-release schema upgrade'}


def main():
    began = time.monotonic()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', required=True, type=Path)
    parser.add_argument('--suite', choices=('recovery', 'faults', 'update', 'all'), default='all')
    parser.add_argument('--results', type=Path, default=ROOT / 'test-results/operations')
    args = parser.parse_args()
    deployment.private_environment_check(ROOT)
    manifest = json.loads(args.manifest.read_text())
    run_id = secrets.token_hex(6)
    results = args.results.resolve() / run_id
    results.mkdir(parents=True)
    summary = {'run_id': run_id, 'suite': args.suite, 'host': platform.system(),
        'started_at': datetime.now(timezone.utc).isoformat(),
        'platform': manifest['platform'], 'revision': manifest['revision'], 'release_dirty': manifest['dirty'],
        'migration_heads': manifest['migration_heads'], 'result': 'failed',
        'scenarios': [], 'audit': False, 'cleanup': False}
    summary['diagnostic_cli_source_sha256'] = hashlib.sha256(
        (ROOT / 'backend/src/infrastructure/cli/diagnose.py').read_bytes()).hexdigest()
    summary['diagnostic_cli_delivery'] = 'test-only read-only source mount; baseline application images unchanged'
    summary['implementation_modules'] = {str(path): hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        for path in ('scripts/operations.py', 'scripts/verify-operations.py',
                     'backend/src/infrastructure/cli/diagnose.py', 'backend/src/infrastructure/observability/diagnostics.py',
                     'backend/tests/operations_support/client.py', 'backend/tests/operations_support/deploy_adapter.py',
                     'backend/tests/browser_support/fake_services.py')}
    summary['local_build_recipe_sha256'] = manifest.get('local_build_recipe_sha256')
    print(f'Operations run {run_id}; report: {results}', flush=True)
    runs = []
    failure = None
    with tempfile.TemporaryDirectory(prefix='tripilot-operations-') as directory:
        private = Path(directory).resolve()
        helper = 'tripilot/operations-verification:' + run_id
        try:
            source = Run(private / 'source', results / 'source', run_id, 'source', manifest)
            runs.append(source)
            summary['docker'] = source.execute(['docker', 'version', '--format',
                '{{.Client.Version}} / {{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}}']).stdout.strip()
            summary['compose'] = source.execute(['docker', 'compose', 'version', '--short']).stdout.strip()
            # The fixture image derives from the normal backend runtime, with test files only here.
            backend = manifest['images']['backend']
            actual = source.execute(['docker', 'image', 'inspect', '--format', '{{.Id}}', backend['ref']]).stdout.strip()
            if actual != backend['image_id']:
                raise ValueError('Backend build reference no longer matches release image')
            source.execute(['docker', 'build', '--build-arg',
                'BACKEND_IMAGE=' + backend['ref'], '-t', helper,
                '-f', str(ROOT / 'backend/tests/deployment_support/Dockerfile'), '.'], timeout=600,
                name='fixture-build')
            source.execute(['docker', 'build', '--build-arg', 'VERIFICATION_IMAGE=' + helper,
                '-t', helper, '-f', str(ROOT / 'backend/tests/operations_support/Dockerfile'), '.'],
                timeout=120, name='operations-fixture-build')
            helper_id = source.execute(['docker', 'image', 'inspect', '--format', '{{.Id}}', helper]).stdout.strip()
            configure(source, helper_id, 40 + secrets.randbelow(30), args.manifest)
            start(source)
            source.reset_supplier()
            saved = source.generate()
            source.read_saved(saved)
            for service, expected in (('api', 'planning.owner'), ('worker', 'planning.transition')):
                log = source.dc('logs', '--no-color', '--tail', '200', service).stdout
                assert expected in log, 'Planning correlation logs are not visible in ' + service
            if args.suite in ('recovery', 'update', 'all'):
                scenario(summary, 'R1-isolated-database-application-restore',
                    lambda: recovery(source, private, results, helper_id, args.manifest, runs, saved))
            if args.suite in ('recovery', 'all'):
                scenario(summary, 'R2-redis-initialization-interrupted-tasks', lambda: redis_reset(source, saved))
                scenario(summary, 'R3-private-state-conditional-jwt', lambda: private_state(source, saved))
            if args.suite in ('faults', 'all'):
                faults(source, summary, saved)
            if args.suite in ('update', 'all'):
                if args.suite == 'all':
                    scenario(summary, 'R1-fresh-pre-update-protection-point',
                        lambda: recovery(source, private, results, helper_id, args.manifest, runs, saved))
                scenario(summary, 'U1-real-update-startup-failure-and-recovery',
                    lambda: update_failure(source, args.manifest, private, saved))
            for run in runs:
                run.audit()
            summary['audit'] = True
        except BaseException as error:  # noqa: BLE001 - cancellation still requires scoped cleanup
            failure = error
            summary['failure'] = type(error).__name__ + ': ' + str(error)
        finally:
            cleanup = True
            cleanup_deadline = time.monotonic() + 120
            for run in reversed(runs):
                try:
                    run.deadline = cleanup_deadline
                    # Bound logs and retain only sanitized diagnostics; never private fixture files.
                    run.dc('logs', '--no-color', '--tail', '200', name='services', timeout=20, check=False)
                    run.cleanup(seconds=max(.1, cleanup_deadline - time.monotonic()))
                except BaseException as error:  # noqa: BLE001 - retain all remaining cleanup attempts
                    cleanup = False
                    summary.setdefault('cleanup_failures', []).append(type(error).__name__ + ': ' + str(error))
            summary['cleanup'] = cleanup
            if runs:
                try:
                    runs[0].deadline = cleanup_deadline
                    runs[0].execute(['docker', 'image', 'rm', helper], check=False, timeout=15)
                except Exception as error:  # noqa: BLE001 - still publish the failure report
                    summary['cleanup'] = False
                    summary['artifact_cleanup_failure'] = type(error).__name__
            if failure is None and passed(summary):
                summary['result'] = 'passed'
            summary['finished_at'] = datetime.now(timezone.utc).isoformat()
            summary['elapsed_seconds'] = round(time.monotonic() - began, 3)
            (results / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    if summary['result'] != 'passed':
        raise RuntimeError('Operations verification failed; inspect sanitized report') from failure
    print('Operations verification passed', flush=True)


if __name__ == '__main__':
    def interrupt(number, _frame):
        raise SystemExit(128 + number)
    signal.signal(signal.SIGTERM, interrupt)
    signal.signal(signal.SIGINT, interrupt)
    main()
