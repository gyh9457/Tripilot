"""Risk regressions against a synthetic executable Docker boundary (no daemon)."""
import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'operations.py'


def load_operations():
    spec = importlib.util.spec_from_file_location('operations', SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class OperationsTests(unittest.TestCase):
    def test_sigterm_cleans_only_owned_inflight_dump(self):
        import signal
        import time
        os.environ['MODE'] = 'hang'
        process = subprocess.Popen([sys.executable, str(SCRIPT), 'backup',
            '--project', 'source', '--runtime', str(self.runtime), '--release', str(self.release),
            '--root', str(self.backups), '--allow-high-usage'], start_new_session=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            deadline = time.monotonic() + 8
            while not (self.root/'active').exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(.05)
            self.assertTrue((self.root/'active').exists(), 'Dump did not reach the injection point')
            process.terminate()
            self.assertNotEqual(process.wait(timeout=8), 0)
            self.assertFalse((self.root/'active').exists(), 'SIGTERM left the owned dump active')
            stops = [call for call in self.recorded() if call[:1] == ['stop']]
            self.assertEqual(len(stops), 1)
            self.assertTrue(stops[0][-1].startswith('source-ops-'))
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.runtime = self.root / 'runtime'
        self.runtime.touch(mode=0o600)
        self.release = self.root / 'release.json'
        self.release.write_text(json.dumps({'dirty': False, 'revision': 'a' * 40,
            'source_hash': 'b' * 64, 'platform': 'linux/amd64', 'migration_heads': ['head1'],
            'images': {kind: {'image_id': 'sha256:' + 'c' * 64} for kind in ('backend', 'frontend')}}))
        self.calls = self.root / 'calls.jsonl'
        docker = self.root / 'docker'
        docker.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys, time
args=sys.argv[1:]
with open(os.environ['CALLS'],'a') as f: f.write(json.dumps(args)+'\\n')
project=args[args.index('--project-name')+1] if '--project-name' in args else os.environ.get('PROJECT','source')
mode=os.environ.get('MODE','')
if args[:2]==['context','show']: print('synthetic')
elif args[:2]==['context','inspect']: print('unix:///synthetic.sock')
elif args[:2]==['container','inspect']:
    project=args[-1].removesuffix('-db')
    print(json.dumps({'id':project+'-db','created':('2020-01-01T00:00:00Z' if mode=='old' else time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())),
        'image':'sha256:'+'d'*64, 'image_ref':'postgres:16.14@sha256:'+'d'*64,
        'project':project,'service':'db','running':True,
        'mounts':[{'Type':'volume','Name':('source' if mode=='shared' else project)+'_postgres_data','Destination':'/var/lib/postgresql/data'}]}))
elif args[:2]==['volume','inspect']:
    project=args[-1].removesuffix('_postgres_data')
    print(json.dumps({'Name':args[-1], 'CreatedAt':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
        'Mountpoint':'/synthetic/'+args[-1], 'Labels':{'com.docker.compose.project':('foreign' if mode=='foreign' else project),'com.docker.compose.volume':'postgres_data'}}))
elif args[:2]==['system','df']: print('Images 0B; Volumes 0B')
elif 'ps' in args:
    if args[-1]=='db': print(project+'-db')
elif 'run' in args:
    script=args[-1]
    if mode=='hang' and 'pg_dump --format' in script:
        pathlib.Path(os.environ['ACTIVE']).write_text(args[args.index('--name')+1]); time.sleep(30)
    if mode=='fail' and 'pg_dump --format' in script:
        print('synthetic-password-do-not-print',file=sys.stderr); sys.exit(1)
    if 'pg_dump --format' in script:
        target=args[args.index('--volume')+1].split(':/backup')[0]
        pathlib.Path(target,'archive.dump').write_bytes(b'PGDMPsynthetic-full-database')
    elif 'pg_restore --list' in script:
        print('TABLE public users owner\\nTABLE public conversations owner\\nTABLE public messages owner\\nTABLE public trips owner\\nTABLE public days owner\\nTABLE public trip_items owner\\nTABLE public model_daily_quotas owner\\nTABLE public planning_operations owner\\nTABLE public planning_runs owner\\nTABLE public planning_external_permits owner\\nTABLE public planning_capacity_guard owner\\nTABLE public alembic_version owner')
    elif 'operations:metadata' in script:
        print(json.dumps({'server_version_num':(170001 if mode=='pgversion' else 160013 if mode=='pgpatch' else 160014),'server_version':'16.14','database':'tripilot',
            'owner':'owner','encoding':'UTF8','collate':'C.UTF-8','ctype':'C.UTF-8','locale_provider':'c','icu_locale':None,
            'extensions':[{'name':'plpgsql','version':'1.0'}], 'roles':[{'name':'owner','superuser':True,'createdb':True,'createrole':True,'inherit':True,'login':True,'replication':True,'bypassrls':True}],
            'memberships':(['unhandled-role'] if mode=='roles' else []), 'tablespaces':[], 'unsupported_acl':False,'settings':[], 'database_bytes':1024,
            'heads':['head1'] if project=='source' or os.environ.get('RESTORED') else [],
            'objects':1 if project=='source' or mode in ('nonempty','schema','function','type') else 0}))
    elif 'operations:heads' in script: print('["head1"]')
    elif 'pg_dump --version' in script: print('pg_dump (PostgreSQL) 16.14')
    elif 'pg_restore --version' in script: print('pg_restore (PostgreSQL) 16.14')
elif args and args[0]=='stop':
    pathlib.Path(os.environ['ACTIVE']).unlink(missing_ok=True)
elif args[:2]==['inspect','--format']: print('false')
''')
        docker.chmod(0o755)
        self.environment = patch.dict(os.environ, {'PATH': str(self.root)+os.pathsep+os.environ['PATH'],
            'CALLS': str(self.calls), 'ACTIVE': str(self.root/'active'), 'MODE':'', 'RESTORED':''})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.module = load_operations()
        filesystem = patch.object(self.module.os, 'statvfs', return_value=SimpleNamespace(
            f_bavail=10*1024**3, f_frsize=1, f_blocks=20*1024**3, f_favail=100000, f_files=200000))
        filesystem.start()
        self.addCleanup(filesystem.stop)
        self.ops = self.module.Operations('source', self.runtime, self.release)
        self.backups = self.root / 'backups'

    def backup(self):
        return self.ops.backup(self.backups)

    def recorded(self):
        return [json.loads(line) for line in self.calls.read_text().splitlines()] if self.calls.exists() else []

    def test_backup_finalizes_private_complete_archive_but_is_not_verified(self):
        backup = self.backup()
        manifest = json.loads((backup/'manifest.json').read_text())
        self.assertEqual(manifest['archive_sha256'], hashlib.sha256(b'PGDMPsynthetic-full-database').hexdigest())
        self.assertEqual(manifest['source']['container_id'], 'source-db')
        self.assertEqual(manifest['heads'], ['head1'])
        self.assertEqual(manifest['release']['revision'], 'a'*40)
        self.assertEqual(manifest['state'], 'created')
        self.assertFalse((backup/'restore_verified.json').exists())
        self.assertFalse(backup.name.endswith('.partial'))
        self.assertEqual(backup.stat().st_mode & 0o777, 0o700)
        for name in ('archive.dump','manifest.json','created.json'):
            self.assertEqual((backup/name).stat().st_mode & 0o777, 0o600)

    def test_foreign_project_cannot_mutate_source_verification_or_pin(self):
        backup = self.backup()
        target = self.module.Operations('target', self.runtime, self.release)
        restored = target.restore(backup, 'source')
        foreign = self.module.Operations('unrelated', self.runtime, self.release)
        with self.assertRaises(self.module.OperationError):
            foreign.pin(backup, 'foreign-pin')
        self.assertFalse((backup/'pin.json').exists())
        with self.assertRaises(self.module.OperationError):
            foreign.verify_backup(backup, restored, {key: True for key in self.module.EVIDENCE})
        self.assertFalse((backup/'restore_verified.json').exists())

    def test_unpin_waits_seven_days_after_update_acceptance(self):
        old = self.backup()
        target = self.module.Operations('target', self.runtime, self.release)
        self.ops.verify_backup(old, target.restore(old, 'source'), {key: True for key in self.module.EVIDENCE})
        self.ops.pin(old, 'update-A')
        pin = json.loads((old/'pin.json').read_text())
        pin['at'] = (self.module.now() - timedelta(days=8)).isoformat()
        self.module.private_json(old/'pin.json', pin)
        with patch.object(self.module, 'now', return_value=self.module.now() + timedelta(seconds=1)):
            newer = self.backup()
            target = self.module.Operations('target', self.runtime, self.release)
            restored = target.restore(newer, 'source')
            self.ops.verify_backup(newer, restored, {key: True for key in self.module.EVIDENCE})
        with self.assertRaises(self.module.OperationError):
            self.ops.pin(old, None, remove=True)
        accepted = self.ops.accept_update(old, 'update-A-verified')
        with self.assertRaises(self.module.OperationError):
            self.ops.pin(old, None, remove=True)
        later = datetime.fromisoformat(accepted['accepted_at']) + timedelta(days=7, seconds=1)
        with patch.object(self.module, 'now', return_value=later):
            self.assertFalse(self.ops.pin(old, None, remove=True)['pinned'])

    def test_malformed_container_diagnostics_are_not_echoed(self):
        from subprocess import CompletedProcess
        with patch.object(self.ops, 'dc', return_value=CompletedProcess([], 1, 'secret-driver-trace', '')):
            result = self.ops.diagnose()
        self.assertEqual(result['status'], 'failed')
        self.assertNotIn('secret-driver-trace', json.dumps(result))

    def test_parent_path_traversal_is_rejected_before_creating_root(self):
        with self.assertRaises(self.module.OperationError):
            self.ops.backup(self.root/'ignored'/'..'/'outside')
        self.assertFalse((self.root/'outside').exists())

    def test_dump_failure_is_sanitized_and_does_not_create_success(self):
        good = self.backup()
        os.environ['MODE']='fail'
        with self.assertRaises(self.module.OperationError) as error: self.backup()
        self.assertNotIn('synthetic-password', str(error.exception))
        self.assertTrue((good/'created.json').exists())
        self.assertEqual(len(list(self.backups.glob('*/created.json'))),1)

    def test_runtime_must_be_external_private_and_project_explicit(self):
        self.runtime.chmod(0o644)
        with self.assertRaises(self.module.OperationError): self.module.Operations('source',self.runtime,self.release)
        self.runtime.chmod(0o600)
        with self.assertRaises(self.module.OperationError): self.module.Operations('',self.runtime,self.release)

    def test_corrupt_archive_cannot_restore_or_verify(self):
        backup=self.backup(); (backup/'archive.dump').write_bytes(b'broken')
        target=self.module.Operations('target',self.runtime,self.release)
        with self.assertRaises(self.module.OperationError): target.restore(backup,'source')
        self.assertFalse(any('pg_restore --exit' in str(c) for c in self.recorded()))

    def test_restore_rejects_same_project_foreign_shared_and_nonempty_before_writes(self):
        backup=self.backup()
        for project,mode in [('source',''),('target','foreign'),('target','shared'),('target','nonempty')]:
            with self.subTest(project=project,mode=mode):
                os.environ['MODE']=mode
                target=self.module.Operations(project,self.runtime,self.release)
                with self.assertRaises(self.module.OperationError): target.restore(backup,'source')
        self.assertFalse(any('pg_restore --exit' in str(c) for c in self.recorded()))

    def test_restore_is_transactional_and_does_not_start_apps_or_migrate(self):
        backup=self.backup()
        target=self.module.Operations('target',self.runtime,self.release)
        result=target.restore(backup,'source')
        self.assertEqual(result['heads'],['head1'])
        self.assertEqual(result['target']['container_id'],'target-db')
        restore=next(c for c in self.recorded() if 'pg_restore --exit' in str(c))
        self.assertIn('--single-transaction --no-owner --no-privileges',restore[-1])
        self.assertNotIn('--clean',restore[-1]); self.assertNotIn('--create',restore[-1])
        self.assertFalse(any('up' in c or 'src.infrastructure.cli.migrate' in str(c) for c in self.recorded()))
        self.assertFalse((backup/'restore_verified.json').exists())

    def test_created_only_and_mismatched_receipt_fail_preflight(self):
        backup=self.backup()
        with self.assertRaises(self.module.OperationError): self.ops.preflight(backup)
        (backup/'restore_verified.json').write_text(json.dumps({'archive_sha256':'wrong'}))
        with self.assertRaises(self.module.OperationError): self.ops.preflight(backup)

    def test_verification_requires_bound_restore_and_application_evidence(self):
        backup=self.backup()
        target=self.module.Operations('target',self.runtime,self.release)
        restored=target.restore(backup,'source')
        with self.assertRaises(self.module.OperationError): self.ops.verify_backup(backup,restored,{})
        receipt=self.ops.verify_backup(backup,restored,{'relationships':True,'application_read':True,'authorization':True,'zero_external_calls':True,'source_unchanged':True})
        self.assertEqual(receipt['state'],'restore_verified')
        self.ops.pin(backup,'update-A')
        checked=self.ops.preflight(backup)
        self.assertTrue(checked['usable'])
        self.assertEqual(checked['heads'],['head1'])
        (backup/'manifest.json').write_text((backup/'manifest.json').read_text()+' ')
        with self.assertRaises(self.module.OperationError): self.ops.preflight(backup)

    def test_symlink_roots_and_backup_children_are_refused(self):
        outside=self.root/'outside'; outside.mkdir(); sentinel=outside/'keep'; sentinel.write_text('keep')
        link=self.root/'link'; link.symlink_to(outside,target_is_directory=True)
        with self.assertRaises(self.module.OperationError): self.ops.backup(link)
        backup=self.backup(); (backup/'unexpected').symlink_to(sentinel)
        with self.assertRaises(self.module.OperationError): self.ops.prune(self.backups,apply=True)
        self.assertEqual(sentinel.read_text(),'keep')

    def test_retention_preserves_latest_verified_pin_unknown_and_partial(self):
        latest=self.backup()
        # Retention dates are private manifest creation timestamps, never directory mtime.
        old=[]
        for index in range(5):
            item=self.backup(); data=json.loads((item/'manifest.json').read_text())
            data['started_at']=(datetime.now(timezone.utc)-timedelta(days=160+index)).isoformat()
            (item/'manifest.json').write_text(json.dumps(data))
            created={'manifest_sha256':hashlib.sha256((item/'manifest.json').read_bytes()).hexdigest()}
            (item/'created.json').write_text(json.dumps(created)); old.append(item)
        self.ops.pin(old[0],'protected')
        restored=self.module.Operations('target',self.runtime,self.release).restore(old[1],'source')
        self.ops.verify_backup(old[1],restored,{key:True for key in ('relationships','application_read','authorization','zero_external_calls','source_unchanged')})
        unknown=self.backups/'unknown'; unknown.mkdir(); (unknown/'keep').write_text('keep')
        partial=self.backups/'aborted.partial'; partial.mkdir()
        preview=self.ops.prune(self.backups)
        self.assertEqual(set(preview['candidates']),{item.name for item in old[2:]})
        self.assertTrue(all(item.exists() for item in old))
        applied=self.ops.prune(self.backups,apply=True)
        self.assertEqual(applied['deleted'],preview['candidates'])
        self.assertTrue(all(item.exists() for item in (latest,old[0],old[1],unknown,partial)))

    def test_disk_and_low_space_fail_without_touching_old_backup(self):
        backup=self.backup()
        disk=self.ops.disk(self.backups)
        self.assertGreater(disk['available_bytes'],0); self.assertIn('available_inodes',disk)
        with patch.object(self.ops,'disk',return_value={'available_bytes':1,'available_inodes':1,'level':'stop'}), self.assertRaises(self.module.OperationError):
            self.backup()
        self.assertTrue((backup/'created.json').exists())

    def test_retention_uses_shanghai_days_iso_weeks_and_calendar_month_union(self):
        template = self.backup()
        dates = ['2027-01-04T00:20:00+08:00', '2027-01-03T23:00:00+08:00',
                 '2027-01-03T22:00:00+08:00', '2026-12-28T23:00:00+08:00',
                 '2026-12-27T23:00:00+08:00', '2026-12-21T12:00:00+08:00',
                 '2026-12-20T23:00:00+08:00', '2026-12-14T12:00:00+08:00',
                 '2026-11-30T12:00:00+08:00', '2026-11-01T12:00:00+08:00',
                 '2026-10-31T12:00:00+08:00']
        names = []
        for index, date in enumerate(dates):
            item = template if index == 0 else self.backups / ('calendar-' + str(index))
            if index:
                shutil.copytree(template, item)
            data = json.loads((item/'manifest.json').read_text())
            data.update(backup_id=item.name, started_at=date, finished_at=date)
            self.module.private_json(item/'manifest.json', data)
            self.module.private_json(item/'created.json', {'manifest_sha256': self.module.digest(item/'manifest.json')})
            names.append(item.name)
        with patch.object(self.module, 'now', return_value=datetime.fromisoformat('2027-01-04T00:30:00+08:00')):
            preview = self.ops.prune(self.backups)
            applied = self.ops.prune(self.backups, apply=True)
        self.assertEqual(set(preview['kept']), {names[index] for index in (0, 1, 3, 4, 6, 8)})
        self.assertEqual(set(applied['deleted']), {names[index] for index in (2, 5, 7, 9, 10)})

    def test_high_usage_requires_opt_in_and_never_bypasses_absolute_space_floor(self):
        high={'available_bytes':2*1024**3,'available_inodes':100,'level':'stop'}
        with patch.object(self.ops,'disk',return_value=high):
            with self.assertRaises(self.module.OperationError): self.backup()
            backup=self.ops.backup(self.backups,allow_high_usage=True)
        self.assertTrue(json.loads((backup/'manifest.json').read_text())['space']['high_usage_override'])
        for available,inodes in [(1024,100),(2*1024**3,0)]:
            with self.subTest(available=available,inodes=inodes), patch.object(self.ops,'disk',return_value={**high,'available_bytes':available,'available_inodes':inodes}), self.assertRaises(self.module.OperationError):
                self.ops.backup(self.backups,allow_high_usage=True)
        self.assertTrue((backup/'created.json').exists())

    def test_receipt_cannot_claim_source_identity_as_restore_target(self):
        backup=self.backup()
        restored=self.module.Operations('target',self.runtime,self.release).restore(backup,'source')
        restored['target']['container_id']='source-db'
        with self.assertRaises(self.module.OperationError):
            self.ops.verify_backup(backup,restored,{key:True for key in ('relationships','application_read','authorization','zero_external_calls','source_unchanged')})

    def test_restore_rejects_object_in_nonpublic_schema_and_old_namespace(self):
        backup=self.backup()
        for mode in ('old','nonempty','schema','function','type'):
            os.environ['MODE']=mode
            with self.assertRaises(self.module.OperationError):
                self.module.Operations('target',self.runtime,self.release).restore(backup,'source')

    def test_pin_mismatch_blocks_preflight_and_early_unpin_is_rejected(self):
        backup=self.backup()
        restored=self.module.Operations('target',self.runtime,self.release).restore(backup,'source')
        self.ops.verify_backup(backup,restored,{key:True for key in ('relationships','application_read','authorization','zero_external_calls','source_unchanged')})
        self.ops.pin(backup,'update-A')
        with self.assertRaises(self.module.OperationError): self.ops.pin(backup,None,remove=True)
        pin=json.loads((backup/'pin.json').read_text()); pin['backup_id']='different-backup'
        (backup/'pin.json').write_text(json.dumps(pin))
        with self.assertRaises(self.module.OperationError): self.ops.preflight(backup)

    def test_dump_fsync_or_enospc_failure_never_finalizes_or_discloses_oserror(self):
        good=self.backup()
        with patch.object(self.module.os,'fsync',side_effect=OSError(28,'synthetic-sensitive-path')), self.assertRaises(self.module.OperationError) as error:
            self.backup()
        self.assertNotIn('synthetic-sensitive-path',str(error.exception))
        self.assertEqual(len(list(self.backups.glob('*/created.json'))),1)
        self.assertTrue((good/'created.json').exists())

    def test_disk_reports_latest_success_and_latest_verified_ages_separately(self):
        backup=self.backup()
        disk=self.ops.disk(self.backups)
        self.assertIsNone(disk['latest_verified_age_seconds'])
        self.assertGreaterEqual(disk['latest_success_age_seconds'],0)
        restored=self.module.Operations('target',self.runtime,self.release).restore(backup,'source')
        self.ops.verify_backup(backup,restored,{key:True for key in ('relationships','application_read','authorization','zero_external_calls','source_unchanged')})
        self.assertGreaterEqual(self.ops.disk(self.backups)['latest_verified_age_seconds'],0)

    def test_existing_custom_roles_and_mismatched_pg_versions_are_rejected(self):
        for mode in ('roles','pgversion','pgpatch'):
            os.environ['MODE']=mode
            with self.assertRaises(self.module.OperationError): self.backup()
        self.assertFalse(any('pg_dump --format' in str(c) for c in self.recorded()))

    def test_restore_recreates_source_extensions_and_verifies_their_versions(self):
        original = self.ops._metadata()
        original['extensions'].append({'name': 'vector', 'version': '0.8.2'})
        with patch.object(self.ops, '_metadata', return_value=original):
            backup = self.backup()
        target = self.module.Operations('target', self.runtime, self.release)
        empty = target._metadata()
        wrong_version = [empty['extensions'][0], {'name': 'vector', 'version': '0.8.3'}]
        for restored_extensions in (original['extensions'], empty['extensions'], wrong_version):
            restored = {**original, 'extensions': restored_extensions}
            with patch.object(target, '_metadata', side_effect=[empty, restored]):
                if restored_extensions == original['extensions']:
                    self.assertEqual(target.restore(backup, 'source')['state'], 'database_restored')
                else:
                    with self.assertRaises(self.module.OperationError):
                        target.restore(backup, 'source')

    def test_receipt_with_source_target_identity_is_rejected_on_reuse(self):
        backup=self.backup()
        restored=self.module.Operations('target',self.runtime,self.release).restore(backup,'source')
        receipt=self.ops.verify_backup(backup,restored,{key:True for key in ('relationships','application_read','authorization','zero_external_calls','source_unchanged')})
        self.ops.pin(backup,'update-A')
        receipt['target']['container_id']='source-db'
        (backup/'restore_verified.json').write_text(json.dumps(receipt))
        with self.assertRaises(self.module.OperationError): self.ops.preflight(backup)

    def test_archive_in_unmanaged_root_is_not_trusted(self):
        backup=self.backup()
        unmanaged=self.root/'unmanaged'; unmanaged.mkdir(mode=0o700)
        import shutil
        copied=Path(shutil.copytree(backup,unmanaged/backup.name))
        with self.assertRaises(self.module.OperationError):
            self.module.Operations('target',self.runtime,self.release).restore(copied,'source')

    def test_timeout_stops_only_exact_owned_oneoff_and_sanitizes_error(self):
        os.environ['MODE']='hang'
        self.ops.dump_timeout=0.2
        with self.assertRaises(self.module.OperationError): self.backup()
        self.assertFalse((self.root/'active').exists())
        stop=next(c for c in self.recorded() if c and c[0]=='stop')
        self.assertRegex(stop[-1],r'^source-ops-[0-9a-f]{32}$')
        self.assertFalse(any('down' in c or 'prune' in c for c in self.recorded()))

    def test_unconfirmed_dump_cleanup_reports_maintenance_and_exact_owned_container(self):
        os.environ['MODE'] = 'hang'
        self.ops.dump_timeout = .2
        original = self.ops._run
        def unavailable(command, **kwargs):
            if command[:2] in (['docker', 'stop'], ['docker', 'rm']):
                raise self.module.OperationError('Container command failed')
            if command[:3] == ['docker', 'ps', '-q']:
                return subprocess.CompletedProcess(command, 0, 'still-running-owned-id\n', '')
            return original(command, **kwargs)
        with patch.object(self.ops, '_run', side_effect=unavailable), self.assertRaises(self.module.OperationError) as error:
            self.backup()
        self.assertIn('cleanup unconfirmed', str(error.exception))
        self.assertIn('keep maintenance', str(error.exception))
        self.assertRegex(str(error.exception), r'source-ops-[0-9a-f]{32}')
        self.assertFalse(list(self.backups.glob('*/created.json')))

    def test_shared_project_lock_prevents_backup_before_docker_access(self):
        with self.ops.lock(), self.assertRaises(self.module.OperationError):
            self.backup()
        self.assertEqual(self.recorded(), [])


if __name__=='__main__': unittest.main()
