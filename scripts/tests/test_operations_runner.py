"""Guard the operations verifier's scope and real deployment forwarding."""
import contextlib
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class RunnerSafetyTests(unittest.TestCase):
    def check_deployment_disconnect(self, transactions):
        runner = module('disconnect_deployment_verifier', 'scripts/verify-deployment.py')
        clock = 0.0
        process = Mock()

        def sleep(seconds):
            nonlocal clock
            clock += seconds

        with tempfile.TemporaryDirectory() as directory:
            results = Path(directory)
            state = results / 'state'
            state.mkdir()
            (state / 'disconnect-0.json').write_text('{"trip":"test-trip"}')
            verified = state / 'disconnect-0.verified'
            process.poll.side_effect = lambda: 0 if verified.exists() else None
            process.returncode = 0
            run = runner.Run(results, results, 'test-run')
            run.execute = Mock(return_value=Mock(stdout='{"network":{"IPAddress":"172.22.0.2"}}'))

            def dc(*args, **kwargs):
                if 'redis-cli' in args:
                    return Mock(stdout='status\n0\nprogress\n0\n')
                if 'psql' in args:
                    return Mock(stdout=transactions(clock))
                if args[:2] == ('ps', '-q'):
                    return Mock(stdout='test-api')
                raise AssertionError(args)

            run.dc = dc
            with patch.object(runner.subprocess, 'Popen', return_value=process), \
                 patch.object(runner.time, 'monotonic', side_effect=lambda: clock), \
                 patch.object(runner.time, 'sleep', side_effect=sleep):
                run.browser('flow')
            self.assertTrue(verified.exists())

    def test_deployment_disconnect_waits_for_database_after_redis(self):
        self.check_deployment_disconnect(lambda clock: '241|0.1' if clock < 0.2 else '')

    def test_deployment_disconnect_reports_a_persistent_transaction(self):
        with self.assertRaisesRegex(RuntimeError, r'SSE disconnect retained idle database transactions after 15s.*241'):
            self.check_deployment_disconnect(lambda clock: '241|15.0')

    def test_deployment_audit_preserves_supplier_owned_report(self):
        runner = module('supplier_report_deployment_verifier', 'scripts/verify-deployment.py')
        run = object.__new__(runner.Run)
        records = {'calls': [{'kind': 'llm'}], 'violations': []}
        run.counter = lambda _service: 0
        run.supplier_records = lambda: records
        with tempfile.TemporaryDirectory() as directory:
            run.results = Path(directory)
            supplier = run.results / 'fake-records.json'
            supplier.write_text('{"owner":"supplier"}')
            supplier.chmod(0o444)
            try:
                run.audit()
                self.assertEqual(supplier.read_text(), '{"owner":"supplier"}')
                self.assertEqual(json.loads((run.results / 'supplier-audit.json').read_text()), records)
            finally:
                supplier.chmod(0o644)

    def test_adapter_selected_migration_image_includes_operations_profile_without_echoing_environment(self):
        adapter = module('migration_profile_adapter', 'backend/tests/operations_support/deploy_adapter.py')
        project = 'tripilot-verify-ops-source-aabbccddeeff'
        args = ['docker', 'compose', '--project-name', project, '--env-file', '/private/runtime.env',
                '-f', '/repo/deploy/compose.production.yml', 'config', '--images', 'migrate']
        def configuration(command, **kwargs):
            self.assertIn('--profile', command)
            self.assertEqual(command[command.index('--profile') + 1], 'operations')
            return json.dumps({'services': {'migrate': {'image': 'sha256:' + 'a' * 64,
                'environment': {'JWT_SECRET': 'synthetic-hidden-config'}}}})
        output = io.StringIO()
        with patch.dict(os.environ, {'OPS_REAL_DOCKER': '/real/docker', 'OPS_PROJECT': project,
                                     'OPS_OVERLAYS': '["/private/overlay.yml"]'}), \
                patch.object(adapter.sys, 'argv', args), \
                patch.object(adapter.subprocess, 'check_output', side_effect=configuration), \
                contextlib.redirect_stdout(output):
            self.assertEqual(adapter.main(), 0)
        self.assertEqual(output.getvalue(), 'sha256:' + 'a' * 64 + '\n')

    def test_private_supplier_dns_denials_cannot_be_hidden_by_business_fallback(self):
        runner = module('audit_operations_verifier', 'scripts/verify-operations.py')
        run = object.__new__(runner.Run)
        run.counter = lambda _service: 0
        run.supplier_records = lambda: {'calls': [{'kind': 'llm'}], 'violations': []}
        with tempfile.TemporaryDirectory() as directory:
            run.private = Path(directory)
            run.results = run.private / 'report'
            run.results.mkdir()
            supplier = run.private / 'supplier-results'
            supplier.mkdir()
            (supplier/'network-violations.jsonl').write_text('{"reason":"synthetic-private-host"}\n')
            with self.assertRaises(RuntimeError):
                run.audit()
            for path in run.results.iterdir():
                self.assertNotIn('synthetic-private-host', path.read_text())

    def test_cleanup_verifies_all_owners_then_stops_containers_together(self):
        runner = module('cleanup_operations_verifier', 'scripts/verify-operations.py')
        run = object.__new__(runner.Run)
        run.registered, run.project = True, 'tripilot-verify-ops-source-aabbccddeeff'
        commands = []
        resources = {'containers': ['one', 'two'], 'volumes': ['vol'], 'networks': ['net']}
        def execute(command, **kwargs):
            commands.append(command)
            if command[:3] == ['docker', 'network', 'rm']:
                resources.update(containers=[], volumes=[], networks=[])
            return subprocess.CompletedProcess(command, 0, run.project + '\n', '')
        run.execute, run.resources = execute, lambda: resources.copy()
        with tempfile.TemporaryDirectory() as directory:
            run.results = Path(directory)
            run.cleanup()
        stops = [command for command in commands if command[:2] == ['docker', 'stop']]
        self.assertEqual(stops, [['docker', 'stop', '--time', '10', 'one', 'two']])
        first_stop = commands.index(stops[0])
        self.assertEqual(sum('inspect' in command for command in commands[:first_stop]), 4)

    def test_scenario_timeout_records_failure_and_propagates(self):
        runner = module('bounded_operations_verifier', 'scripts/verify-operations.py')
        summary = {'scenarios': []}
        with self.assertRaises(TimeoutError):
            runner.scenario(summary, 'timeout-check', lambda: time.sleep(.2), timeout=.01)
        self.assertEqual(summary['scenarios'][0]['result'], 'failed')
        self.assertLess(summary['scenarios'][0]['seconds'], .15)

    def test_existing_or_production_project_cannot_be_selected(self):
        runner = module('operations_verifier', 'scripts/verify-operations.py')
        for project in ('tripilot-production', 'tripilot_dev', 'tripilot-verify-ops-source-../other'):
            with self.subTest(project=project), self.assertRaises(ValueError):
                runner.validate_project(project)
        runner.validate_project('tripilot-verify-ops-source-aabbccddeeff')

    def test_failure_cleanup_and_missing_audit_prevent_pass(self):
        runner = module('operations_verifier', 'scripts/verify-operations.py')
        good = {'suite': 'recovery', 'scenarios': [
            {'name': 'R1-isolated-database-application-restore', 'result': 'passed'},
            {'name': 'R2-redis-initialization-interrupted-tasks', 'result': 'passed'},
            {'name': 'R3-private-state-conditional-jwt', 'result': 'passed'}],
            'cleanup': True, 'audit': True}
        self.assertTrue(runner.passed(good))
        for change in ({'cleanup': False}, {'audit': False}, {'scenarios': []},
                       {'scenarios': [{'result': 'failed'}]}):
            self.assertFalse(runner.passed({**good, **change}))
        self.assertFalse(runner.passed({**good, 'scenarios': good['scenarios'][:1]}))

    def test_adapter_adds_overlays_only_to_exact_project(self):
        adapter = module('operations_adapter', 'backend/tests/operations_support/deploy_adapter.py')
        args = ['compose', '--project-name', 'tripilot-verify-ops-source-aabbccddeeff',
                '--env-file', '/private/runtime.env', '-f', '/repo/deploy/compose.production.yml',
                'up', '-d', 'api']
        result = adapter.compose_arguments(args, args[2], ['/private/overlay.yml'])
        self.assertEqual(result[-5:], ['-f', '/private/overlay.yml', 'up', '-d', 'api'])
        self.assertEqual(result[:7], args[:7])
        with self.assertRaises(ValueError):
            adapter.compose_arguments(args, 'tripilot-production', ['/private/overlay.yml'])
        with self.assertRaises(ValueError):
            adapter.compose_arguments(['compose', 'up'], args[2], ['/private/overlay.yml'])


if __name__ == '__main__':
    unittest.main()
