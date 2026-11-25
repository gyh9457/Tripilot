#!/usr/bin/env python3
"""Explicit, fail-closed PostgreSQL protection points; never print runtime contents."""
import argparse
import fcntl
import hashlib
import json
import os
import re
import signal
import stat
import subprocess
import sys
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
FORMAT = 'tripilot-postgresql-v1'
REQUIRED_TABLES = {'users', 'conversations', 'messages', 'trips', 'days', 'trip_items',
                   'model_daily_quotas', 'planning_operations', 'planning_runs',
                   'planning_external_permits', 'planning_capacity_guard', 'alembic_version'}
EVIDENCE = ('relationships', 'application_read', 'authorization', 'zero_external_calls', 'source_unchanged')
PG_ENV = 'export PGPASSWORD="$POSTGRES_PASSWORD"; '
PSQL = 'psql -X -w -h db -U "$POSTGRES_USER" -d "$POSTGRES_DB" -v ON_ERROR_STOP=1 -At '
# Deliberately select metadata, never role password hashes or arbitrary settings.
METADATA = """SELECT json_build_object(
 'server_version_num',current_setting('server_version_num')::int,
 'server_version',current_setting('server_version'),
 'database',d.datname,'owner',pg_get_userbyid(d.datdba),'encoding',pg_encoding_to_char(d.encoding),
 'collate',d.datcollate,'ctype',d.datctype,'locale_provider',d.datlocprovider,'icu_locale',d.daticulocale,
 'extensions',(SELECT coalesce(json_agg(json_build_object('name',extname,'version',extversion) ORDER BY extname),'[]') FROM pg_extension),
 'roles',(SELECT coalesce(json_agg(json_build_object('name',rolname,'superuser',rolsuper,'createdb',rolcreatedb,'createrole',rolcreaterole,'inherit',rolinherit,'login',rolcanlogin,'replication',rolreplication,'bypassrls',rolbypassrls) ORDER BY rolname),'[]') FROM pg_roles WHERE rolname !~ '^pg_'),
 'memberships',(SELECT coalesce(json_agg(json_build_object('role',pg_get_userbyid(roleid),'member',pg_get_userbyid(member))),'[]') FROM pg_auth_members WHERE pg_get_userbyid(member) !~ '^pg_'),
 'tablespaces',(SELECT coalesce(json_agg(spcname),'[]') FROM pg_tablespace WHERE spcname NOT IN ('pg_default','pg_global')),
 'unsupported_acl',d.datacl IS NOT NULL OR EXISTS (SELECT 1 FROM pg_class WHERE relnamespace IN (SELECT oid FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema') AND relacl IS NOT NULL) OR EXISTS (SELECT 1 FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema' AND ((nspname <> 'public' AND nspacl IS NOT NULL) OR (nspname='public' AND nspacl IS DISTINCT FROM ARRAY['pg_database_owner=UC/pg_database_owner','=U/pg_database_owner']::aclitem[]))) OR EXISTS (SELECT 1 FROM pg_proc WHERE pronamespace IN (SELECT oid FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname <> 'information_schema') AND proacl IS NOT NULL),
 'settings',(SELECT coalesce(json_agg(setting),'[]') FROM pg_db_role_setting s CROSS JOIN LATERAL unnest(s.setconfig) setting WHERE s.setdatabase IN (0,d.oid) AND s.setrole IN (0,d.datdba)),
 'database_bytes',pg_database_size(d.oid),
 'objects',(SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
 + (SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
 + (SELECT count(*) FROM pg_type t JOIN pg_namespace n ON n.oid=t.typnamespace WHERE n.nspname !~ '^pg_' AND n.nspname <> 'information_schema')
 + (SELECT count(*) FROM pg_namespace WHERE nspname !~ '^pg_' AND nspname NOT IN ('information_schema','public'))
) FROM pg_database d WHERE d.datname=current_database();"""
HEADS = "SELECT coalesce(json_agg(version_num ORDER BY version_num),'[]') FROM alembic_version"


class OperationError(Exception):
    pass


class CleanupError(OperationError):
    """An owned container may still be active; preserve the operator action."""


def now():
    return datetime.now(timezone.utc)


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError()
        return parsed.astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        raise OperationError('Invalid protection-point timestamp') from None


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(part)
    return h.hexdigest()


def private_json(path, data):
    temporary = path.with_name('.' + path.name + '-' + uuid.uuid4().hex)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(descriptor, 'w') as stream:
            json.dump(data, stream, indent=2, sort_keys=True)
            stream.write('\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def no_links(path):
    if '..' in Path(path).parts:
        raise OperationError('Parent path traversal is not allowed')
    path = Path(os.path.abspath(path))
    if any(part.is_symlink() for part in (path, *path.parents)):
        raise OperationError('Symlink paths are not allowed')
    return path


def read_json(path):
    try:
        no_links(path)
        if not stat.S_ISREG(path.stat().st_mode) or path.stat().st_mode & 0o077:
            raise OperationError('Protection files must be private regular files')
        return json.loads(path.read_text())
    except (OSError, ValueError, TypeError):
        raise OperationError('Missing or invalid protection metadata') from None


class Operations:
    dump_timeout = 300
    restore_timeout = 600

    def __init__(self, project: str, runtime: Path, release: Path, compose_files: list[Path] | None = None):
        if not re.fullmatch(r'[a-z0-9][a-z0-9_-]*', project):
            raise OperationError('An explicit valid project is required')
        self.project = project
        self.runtime = no_links(Path(runtime).expanduser())
        try:
            mode = self.runtime.stat().st_mode
            if not stat.S_ISREG(mode) or stat.S_IMODE(mode) != 0o600 or self.runtime.resolve().is_relative_to(ROOT):
                raise OperationError('Runtime must be an external private file (0600)')
        except OSError:
            raise OperationError('Runtime must be an external private file (0600)') from None
        self.release_path = Path(release)
        try:
            data = json.loads(self.release_path.read_text())
            if data['dirty'] is not False or not data['migration_heads']:
                raise ValueError()
            # Public fields only: do not copy arbitrary metadata into reports.
            self.release = {key: data[key] for key in ('revision', 'source_hash', 'platform', 'migration_heads', 'images')}
            for kind in ('backend', 'frontend'):
                if not re.fullmatch(r'sha256:[0-9a-f]{64}', data['images'][kind]['image_id']):
                    raise ValueError()
        except (OSError, ValueError, KeyError, TypeError):
            raise OperationError('A clean immutable release manifest is required') from None
        self.compose_files = compose_files or [ROOT / 'deploy/compose.production.yml']
        self.base = ['docker', 'compose', '--project-name', project, '--env-file', str(self.runtime)]
        for file in self.compose_files:
            self.base.extend(('-f', str(file)))

    @contextmanager
    def lock(self):
        try:
            descriptor = os.open(self.runtime.parent / f'.{self.project}.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (OSError, BlockingIOError):
            if 'descriptor' in locals():
                os.close(descriptor)
            raise OperationError('Another operation holds the project lock') from None
        try:
            yield
        finally:
            os.close(descriptor)

    def _run(self, command, *, timeout=30, text=True, check=True):
        try:
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                    stdin=subprocess.DEVNULL, text=text, timeout=timeout, check=False,
                                    env={**os.environ, 'TRIPILOT_RUNTIME_FILE': str(self.runtime)})
        except (OSError, subprocess.TimeoutExpired):
            raise OperationError('Container command failed or timed out; inspect sanitized local diagnostics') from None
        if check and result.returncode:
            raise OperationError('Container command failed; inspect sanitized local diagnostics')
        return result

    def dc(self, *args, timeout=180, text=True, check=True):
        return self._run([*self.base, *args], timeout=timeout, text=text, check=check)

    def _oneoff(self, script, directory=None, *, readonly=True, timeout=30):
        name = f'{self.project}-ops-{uuid.uuid4().hex}'
        arguments = ['run', '--rm', '--no-deps', '--name', name, '--user', f'{os.getuid()}:{os.getgid()}']
        if directory is not None:
            # The archive stays on disk; no binary dump or credentials in stdout/argv.
            arguments += ['--volume', f'{directory}:/backup' + (':ro' if readonly else '')]
        arguments += ['--entrypoint', '/bin/sh', 'db', '-ec', 'umask 077; ' + PG_ENV + script]
        try:
            return self.dc(*arguments, timeout=timeout).stdout.strip()
        except (OperationError, KeyboardInterrupt, SystemExit):
            # Killing Compose alone leaves pg_dump/pg_restore alive. Stop this exact
            # uniquely owned container, then confirm it no longer runs.
            for command in (['docker', 'stop', '--time', '5', name], ['docker', 'rm', '-f', name]):
                try:
                    self._run(command, timeout=15)
                except OperationError:
                    pass
            try:
                running = self._run(['docker', 'ps', '-q', '--filter', f'name=^/{name}$'], timeout=10).stdout.strip()
            except OperationError:
                running = 'unknown'
            if running:
                raise CleanupError('Owned operation cleanup unconfirmed; keep maintenance and inspect ' + name) from None
            raise

    def _sql(self, sql, marker=''):
        # SQL is internally constructed; single quotes are escaped for sh only.
        quoted = "'" + sql.replace("'", "'\\''") + "'"
        return self._oneoff(f'# operations:{marker}\n' + PSQL + '-c ' + quoted)

    def _metadata(self):
        try:
            metadata = json.loads(self._sql(METADATA, 'metadata'))
            if metadata['server_version_num'] != 160014:
                raise OperationError('Only the recorded PostgreSQL 16.14 baseline is supported')
            if metadata['database'] in ('postgres','template0','template1'):
                raise OperationError('System databases are outside the application backup scope')
            roles = metadata['roles']
            if (len(roles) != 1 or roles[0]['name'] != metadata['owner']
                    or metadata['memberships'] or metadata['tablespaces'] or metadata['unsupported_acl']
                    or metadata['settings']):
                raise OperationError('Additional roles, grants, tablespaces or settings need explicit reconstruction rules')
            return metadata
        except (ValueError, KeyError, TypeError):
            raise OperationError('Incomplete PostgreSQL metadata') from None

    def _heads(self):
        try:
            return json.loads(self._sql(HEADS, 'heads'))
        except (ValueError, TypeError):
            raise OperationError('Unable to verify actual migration heads') from None

    def _identity(self):
        containers = self.dc('ps', '-q', 'db', timeout=20).stdout.split()
        if len(containers) != 1:
            raise OperationError('Exactly one running project database is required')
        template = ('{"id":{{json .Id}},"created":{{json .Created}},"image":{{json .Image}},'
                    '"image_ref":{{json .Config.Image}},"project":{{json (index .Config.Labels "com.docker.compose.project")}},'
                    '"service":{{json (index .Config.Labels "com.docker.compose.service")}},'
                    '"running":{{json .State.Running}},"mounts":{{json .Mounts}}}')
        try:
            container = json.loads(self._run(['docker', 'container', 'inspect', '--format', template, containers[0]]).stdout)
            if container['project'] != self.project or container['service'] != 'db' or not container['running']:
                raise OperationError('Database container ownership is unverified')
            mounts = [m for m in container['mounts'] if m['Destination'] == '/var/lib/postgresql/data']
            if len(mounts) != 1 or mounts[0]['Type'] != 'volume':
                raise OperationError('Database must use a private Compose named volume')
            volume = json.loads(self._run(['docker', 'volume', 'inspect', '--format', '{{json .}}', mounts[0]['Name']]).stdout)
            labels = volume.get('Labels') or {}
            if labels.get('com.docker.compose.project') != self.project or labels.get('com.docker.compose.volume') != 'postgres_data':
                raise OperationError('External or foreign database volumes are not allowed')
            context = self._run(['docker', 'context', 'show']).stdout.strip()
            endpoint = self._run(['docker', 'context', 'inspect', '--format', '{{json .Endpoints.docker.Host}}', context]).stdout.strip()
            return {'project': self.project, 'container_id': container['id'], 'container_created': container['created'],
                    'image_id': container['image'], 'image_ref': container['image_ref'], 'volume_name': volume['Name'],
                    'volume_created': volume['CreatedAt'], 'volume_mountpoint': volume['Mountpoint'],
                    'context': context, 'context_fingerprint': hashlib.sha256(endpoint.encode()).hexdigest()}
        except (ValueError, KeyError, TypeError):
            raise OperationError('Incomplete Docker ownership metadata') from None

    def _root(self, root, create=False):
        root = no_links(Path(root).expanduser())
        resolved = root.resolve()
        if (resolved == Path('/') or resolved.is_relative_to(ROOT) or ROOT.is_relative_to(resolved)
                or any(resolved.is_relative_to(Path(base)) for base in ('/var/lib/docker', '/var/lib/containers'))):
            raise OperationError('Unsafe backup root')
        if create:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not root.is_dir() or root.stat().st_mode & 0o077:
            raise OperationError('Backup root must be a private directory (0700)')
        marker = root / '.tripilot-backups.json'
        if not marker.exists() and create:
            # Never adopt a nonempty unrecognized directory.
            if any(root.iterdir()):
                raise OperationError('Backup root is not an empty managed directory')
            private_json(marker, {'format': FORMAT, 'project': self.project})
        owner = read_json(marker)
        if owner != {'format': FORMAT, 'project': self.project}:
            raise OperationError('Backup root ownership does not match project')
        return root

    def _check_backup(self, backup):
        backup = no_links(backup)
        if not backup.is_dir() or backup.name.endswith('.partial') or backup.stat().st_mode & 0o077:
            raise OperationError('Backup is not a completed private directory')
        for file in backup.iterdir():
            if file.is_symlink() or not file.is_file():
                raise OperationError('Backup contains an unsafe child')
        manifest = read_json(backup / 'manifest.json')
        created = read_json(backup / 'created.json')
        if read_json(backup.parent/'.tripilot-backups.json') != {'format': FORMAT, 'project': manifest.get('source',{}).get('project')}:
            raise OperationError('Backup root ownership does not match manifest')
        try:
            expected_name = manifest['backup_id']
            if (manifest['format'] != FORMAT or manifest['state'] != 'created' or backup.name != expected_name
                    or not manifest['heads'] or manifest['heads'] != manifest['release']['migration_heads']
                    or created['manifest_sha256'] != digest(backup / 'manifest.json')):
                raise OperationError('Backup manifest identity or receipt mismatch')
            archive = backup / 'archive.dump'
            if (archive.stat().st_mode & 0o077 or not archive.stat().st_size
                    or archive.stat().st_size != manifest['archive_bytes'] or digest(archive) != manifest['archive_sha256']):
                raise OperationError('Archive size or checksum mismatch')
            timestamp(manifest['started_at']); timestamp(manifest['finished_at'])
            return manifest
        except (OSError, KeyError, TypeError, ValueError):
            raise OperationError('Backup is incomplete or damaged') from None

    def _tools(self):
        tools = {tool: self._oneoff(f'{tool} --version') for tool in ('pg_dump', 'pg_restore')}
        if any(not re.search(r'\b16\.14\b', version) for version in tools.values()):
            raise OperationError('PostgreSQL tool version does not match baseline')
        return tools

    def _toc(self, backup):
        toc = self._oneoff('pg_restore --list /backup/archive.dump', backup)
        tables = set(re.findall(r'\bTABLE public (\w+) ', toc))
        if not REQUIRED_TABLES.issubset(tables):
            raise OperationError('Archive is missing required application tables')

    def backup(self, root: Path, *, allow_high_usage=False) -> Path:
        with self.lock():
            root = self._root(root, create=True)
            source = self._identity()
            if root.resolve().is_relative_to(Path(source['volume_mountpoint'])):
                raise OperationError('Backup root must not be inside a database volume')
            metadata = self._metadata()
            heads = self._heads()
            if sorted(heads) != sorted(self.release['migration_heads']):
                raise OperationError('Actual database heads do not match release')
            tools = self._tools()
            archives = [self._check_backup(item)['archive_bytes'] for item in root.iterdir()
                        if item.is_dir() and not item.name.endswith('.partial') and (item/'created.json').exists()]
            space = self.disk(root)
            needed = max(1024**3, 2 * (max(archives) if archives else metadata['database_bytes']))
            if (space['level'] == 'stop' and not allow_high_usage) or space['available_bytes'] < needed or space['available_inodes'] < 10:
                raise OperationError('Insufficient backup space or inodes; existing protection points preserved')
            started = now()
            backup_id = f"{started.strftime('%Y%m%dT%H%M%SZ')}-{self.project}-{self.release['revision'][:8]}-{uuid.uuid4().hex}"
            partial = root / (backup_id + '.partial')
            partial.mkdir(mode=0o700)
            try:
                self._oneoff('pg_dump --format=custom --lock-wait-timeout=5s -w -h db -U "$POSTGRES_USER" -d "$POSTGRES_DB" --file=/backup/archive.dump',
                             partial, readonly=False, timeout=self.dump_timeout)
                archive = partial / 'archive.dump'
                if not archive.is_file() or archive.is_symlink() or archive.stat().st_size == 0:
                    raise OperationError('Database dump is empty or invalid')
                archive.chmod(0o600)
                self._toc(partial)
                if self._heads() != heads:
                    raise OperationError('Migration heads changed during backup')
                files = [*self.compose_files, ROOT/'deploy/nginx/nginx.conf',
                         ROOT/'deploy/nginx/tls.conf', ROOT/'deploy/nginx/control.sh']
                manifest = {'format': FORMAT, 'state': 'created', 'backup_id': backup_id, 'source': source,
                            'release': self.release, 'heads': heads, 'postgres': metadata, 'tools': tools,
                            'space': {'high_usage_override': bool(allow_high_usage), 'required_bytes': needed, 'available_bytes': space['available_bytes'], 'available_inodes': space['available_inodes'], 'level': space['level']},
                            'configuration_id': os.environ.get('TRIPILOT_CONFIG_ID', 'operator-unrecorded'),
                            'files': {str(file.relative_to(ROOT)) if file.is_relative_to(ROOT) else file.name: digest(file)
                                      for file in files},
                            'started_at': started.isoformat(), 'finished_at': now().isoformat(),
                            'archive_bytes': archive.stat().st_size, 'archive_sha256': digest(archive)}
                private_json(partial / 'manifest.json', manifest)
                private_json(partial / 'created.json', {'state': 'created', 'manifest_sha256': digest(partial / 'manifest.json')})
                target = root / backup_id
                partial.rename(target)
                return target
            except (OSError, OperationError, KeyboardInterrupt) as error:
                # Keep partial artifacts for explicit operator inspection; never clean old backups.
                try:
                    private_json(partial / 'failed.json', {'state': 'failed', 'reason': 'Backup did not complete', 'at': now().isoformat()})
                except OSError:
                    pass  # ENOSPC can also prevent recording the sanitized failure.
                if isinstance(error, CleanupError):
                    raise
                raise OperationError('Backup failed; incomplete artifact retained without a success marker') from None

    def restore(self, backup: Path, source_project: str) -> dict:
        with self.lock():
            manifest = self._check_backup(backup)
            if (source_project != manifest['source']['project'] or self.project == source_project
                    or self.release != manifest['release']):
                raise OperationError('Restore requires a distinct target and the original release')
            target = self._identity()
            source = manifest['source']
            if target['context_fingerprint'] == source['context_fingerprint'] and (
                    target['container_id'] == source['container_id'] or target['volume_name'] == source['volume_name']):
                raise OperationError('Restore must not write the source database instance or volume')
            cutoff = now() - timedelta(hours=1)
            if timestamp(target['container_created']) < cutoff or timestamp(target['volume_created']) < cutoff:
                raise OperationError('Restore requires a newly created target container and volume')
            # Target services must still be stopped. Never launch application code here.
            active = self.dc('ps', '-q', '--status', 'running', 'api', 'worker', timeout=20).stdout.strip()
            if active:
                raise OperationError('Target API and Worker must be confirmed stopped')
            metadata = self._metadata()
            original = manifest['postgres']
            fields = ('server_version_num', 'encoding', 'collate', 'ctype', 'locale_provider', 'icu_locale')
            if (any(metadata[key] != original[key] for key in fields) or target['image_id'] != source['image_id']
                    or any(extension not in original['extensions'] for extension in metadata['extensions'])):
                raise OperationError('Target PostgreSQL image, locale or extensions do not match backup')
            if ({key:value for key,value in metadata['roles'][0].items() if key != 'name'}
                    != {key:value for key,value in original['roles'][0].items() if key != 'name'}):
                raise OperationError('Target owner attributes differ from the recorded owner role')
            if metadata['objects']:
                raise OperationError('Restore target contains application objects')
            if self._tools() != manifest['tools']:
                raise OperationError('Restore tools differ from recorded backup tools')
            self._toc(backup)
            self._oneoff('pg_restore --exit-on-error --single-transaction --no-owner --no-privileges -w -h db -U "$POSTGRES_USER" -d "$POSTGRES_DB" /backup/archive.dump',
                         backup, timeout=self.restore_timeout)
            if self._metadata()['extensions'] != original['extensions']:
                raise OperationError('Restored PostgreSQL extensions do not match backup; keep maintenance')
            heads = self._heads()
            if heads != manifest['heads']:
                raise OperationError('Restored database heads do not match the original release; keep maintenance')
            return {'state': 'database_restored', 'backup_id': manifest['backup_id'],
                    'archive_sha256': manifest['archive_sha256'], 'manifest_sha256': digest(backup/'manifest.json'),
                    'target': target, 'source': source, 'heads': heads, 'release': manifest['release'], 'at': now().isoformat()}

    def verify_backup(self, backup, restored, evidence):
        """Record external application/relationship assertions, never infer them from pg_restore."""
        with self.lock():
            manifest = self._check_backup(backup)
            if manifest['source']['project'] != self.project or manifest['release'] != self.release:
                raise OperationError('Verification must hold the source project lock and original release')
            try:
                if (restored['state'] != 'database_restored' or restored['backup_id'] != manifest['backup_id']
                        or restored['archive_sha256'] != manifest['archive_sha256']
                        or restored['manifest_sha256'] != digest(backup/'manifest.json')
                        or restored['heads'] != manifest['heads'] or restored['release'] != manifest['release']
                        or restored['target']['project'] == manifest['source']['project']
                        or (restored['target']['context_fingerprint'] == manifest['source']['context_fingerprint']
                            and (restored['target']['container_id'] == manifest['source']['container_id']
                                 or restored['target']['volume_name'] == manifest['source']['volume_name']))
                        or any(evidence.get(key) is not True for key in EVIDENCE)):
                    raise OperationError('Restore and explicit application/relationship assertions are required')
            except (KeyError, TypeError):
                raise OperationError('Incomplete restore verification evidence') from None
            receipt = {**restored, 'state': 'restore_verified', 'verified_at': now().isoformat(),
                       'evidence': {key: True for key in EVIDENCE}}
            private_json(backup/'restore_verified.json', receipt)
            return receipt

    def _receipt(self, backup, manifest):
        path = backup/'restore_verified.json'
        if not path.exists():
            return None
        receipt = read_json(path)
        try:
            if (receipt['state'] != 'restore_verified' or receipt['backup_id'] != manifest['backup_id']
                    or receipt['archive_sha256'] != manifest['archive_sha256']
                    or receipt['manifest_sha256'] != digest(backup/'manifest.json')
                    or receipt['heads'] != manifest['heads'] or receipt['release'] != manifest['release']
                    or receipt['target']['project'] == manifest['source']['project']
                    or (receipt['target']['context_fingerprint'] == manifest['source']['context_fingerprint']
                        and (receipt['target']['container_id'] == manifest['source']['container_id']
                             or receipt['target']['volume_name'] == manifest['source']['volume_name']))
                    or any(receipt['evidence'].get(key) is not True for key in EVIDENCE)):
                raise OperationError('Restore verification receipt mismatch')
            timestamp(receipt['verified_at'])
            return receipt
        except (KeyError, TypeError):
            raise OperationError('Invalid restore verification receipt') from None

    def pin(self, backup, reason, *, remove=False):
        with self.lock():
            manifest = self._check_backup(backup)
            if manifest['source']['project'] != self.project or manifest['release'] != self.release:
                raise OperationError('Pin changes must hold the source project lock and original release')
            if remove:
                pin = read_json(backup/'pin.json')
                if (pin.get('backup_id') != manifest['backup_id'] or not pin.get('accepted_at')
                        or now() - timestamp(pin['accepted_at']) < timedelta(days=7)):
                    raise OperationError('Protection remains pinned until seven days after explicit update acceptance')
                newer_verified = False
                for other in backup.parent.iterdir():
                    if other.is_dir() and not other.name.endswith('.partial') and (other/'created.json').exists():
                        other_manifest = self._check_backup(other)
                        if (other_manifest['source']['project'] == self.project
                                and timestamp(other_manifest['started_at']) > timestamp(manifest['started_at'])
                                and self._receipt(other, other_manifest)):
                            newer_verified = True
                if not newer_verified:
                    raise OperationError('Unpin requires a newer restore-verified protection point')
                (backup/'pin.json').unlink()
            else:
                if not reason or len(reason) > 100 or not re.fullmatch(r'[A-Za-z0-9_. -]+', reason):
                    raise OperationError('Pin requires a short non-sensitive operator reference')
                private_json(backup/'pin.json', {'backup_id': manifest['backup_id'], 'reason': reason, 'at': now().isoformat()})
            return {'backup_id': manifest['backup_id'], 'pinned': not remove}

    def accept_update(self, backup, reference):
        """Record an operator's completed update validation; never infer acceptance."""
        with self.lock():
            manifest = self._check_backup(backup)
            if manifest['source']['project'] != self.project or manifest['release'] != self.release:
                raise OperationError('Update acceptance must hold the source project lock and original release')
            pin = read_json(backup/'pin.json')
            if pin.get('backup_id') != manifest['backup_id'] or not self._receipt(backup, manifest):
                raise OperationError('Acceptance requires the pinned verified protection point')
            if not reference or not re.fullmatch(r'[A-Za-z0-9_. -]{1,100}', reference):
                raise OperationError('A short non-sensitive acceptance reference is required')
            pin.update(accepted_at=now().isoformat(), acceptance_reference=reference)
            private_json(backup/'pin.json', pin)
            return {'backup_id': manifest['backup_id'], 'accepted_at': pin['accepted_at']}

    def preflight(self, backup, *, max_age_hours=24):
        manifest = self._check_backup(backup)
        if manifest['source']['project'] != self.project or manifest['release'] != self.release:
            raise OperationError('Protection point does not match the current project/release')
        receipt = self._receipt(backup, manifest)
        age = (now() - timestamp(manifest['started_at'])).total_seconds()
        if receipt is None or age < 0 or age > max_age_hours * 3600 or not (backup/'pin.json').exists():
            raise OperationError('Update requires a recent restore-verified pinned protection point')
        if read_json(backup/'pin.json').get('backup_id') != manifest['backup_id']:
            raise OperationError('Pinned protection point identity mismatch')
        return {'usable': True, 'backup_id': manifest['backup_id'], 'heads': manifest['heads'],
                'age_seconds': age, 'verified_at': receipt['verified_at'], 'release': manifest['release']}

    def prune(self, root, *, apply=False):
        with self.lock():
            root = self._root(root)
            backups = []
            allowed = {'archive.dump', 'manifest.json', 'created.json', 'restore_verified.json', 'pin.json'}
            for item in root.iterdir():
                if item.is_symlink():
                    raise OperationError('Symlink found in managed backup root')
                if not item.is_dir() or item.name.endswith('.partial') or not (item/'created.json').exists():
                    continue
                manifest = self._check_backup(item)
                if manifest['source']['project'] != self.project:
                    raise OperationError('Foreign backup in managed root')
                if {child.name for child in item.iterdir()} - allowed:
                    raise OperationError('Unknown files in completed backup; manual inspection required')
                receipt = self._receipt(item, manifest)
                backups.append((item, manifest, receipt))
            if not backups:
                raise OperationError('No valid protection point; automatic retention is disabled')
            backups.sort(key=lambda item: timestamp(item[1]['started_at']), reverse=True)
            keep = {backups[0][0].name}
            verified = [row for row in backups if row[2]]
            if verified:
                keep.add(verified[0][0].name)
            local_now = now().astimezone(ZoneInfo('Asia/Shanghai'))
            current_week = local_now.date() - timedelta(days=local_now.weekday())
            month = local_now.year * 12 + local_now.month
            buckets = set()
            for path, manifest, _ in backups:
                if (path/'pin.json').exists():
                    if read_json(path/'pin.json').get('backup_id') != manifest['backup_id']:
                        raise OperationError('Pinned protection point identity mismatch')
                    keep.add(path.name)
                date = timestamp(manifest['started_at']).astimezone(ZoneInfo('Asia/Shanghai')).date()
                age = (local_now.date() - date).days
                week_age = (current_week - (date - timedelta(days=date.weekday()))).days // 7
                month_age = month - (date.year * 12 + date.month)
                for enabled, key in ((0 <= age < 7, ('day', date.isoformat())),
                                     (0 <= week_age < 4, ('week', *date.isocalendar()[:2])),
                                     (0 <= month_age < 3, ('month', date.year, date.month))):
                    if enabled and key not in buckets:
                        buckets.add(key); keep.add(path.name)
            candidates = [path.name for path, _, _ in backups if path.name not in keep]
            deleted = []
            if apply:
                for name in candidates:
                    path = root/name
                    self._check_backup(path)
                    # Flat known files only: never recursively traverse arbitrary data.
                    for child in path.iterdir():
                        if child.name not in allowed or child.is_symlink() or not child.is_file():
                            raise OperationError('Backup changed during pruning')
                    for child in path.iterdir():
                        child.unlink()
                    path.rmdir(); deleted.append(name)
            return {'dry_run': not apply, 'candidates': candidates, 'deleted': deleted, 'kept': sorted(keep)}

    def disk(self, root: Path) -> dict:
        root = self._root(root)
        usage = os.statvfs(root)
        available = usage.f_bavail * usage.f_frsize
        used = 1 - usage.f_bavail / usage.f_blocks if usage.f_blocks else 1
        inodes_used = 1 - usage.f_favail / usage.f_files if usage.f_files else 1
        level = 'stop' if max(used, inodes_used) >= .9 else 'warning' if max(used, inodes_used) >= .8 else 'ok'
        total = 0
        successful = []
        verified = []
        for item in root.iterdir():
            if item.is_symlink():
                continue
            if item.is_dir() and (item/'created.json').exists() and not item.name.endswith('.partial'):
                manifest = self._check_backup(item)
                total += manifest['archive_bytes']
                successful.append(timestamp(manifest['started_at']))
                if self._receipt(item, manifest):
                    verified.append(timestamp(manifest['started_at']))
        return {'available_bytes': available, 'available_inodes': usage.f_favail,
                'used_percent': round(used*100,2), 'inode_used_percent': round(inodes_used*100,2),
                'backup_archive_bytes': total, 'level': level,
                'latest_success_age_seconds': (now()-max(successful)).total_seconds() if successful else None,
                'latest_verified_age_seconds': (now()-max(verified)).total_seconds() if verified else None,
                'docker_summary': self._run(['docker', 'system', 'df'], timeout=20).stdout.strip()}

    def diagnose(self, operation_id=None):
        """Inspect existing containers only; never restart or submit work."""
        deadline = monotonic() + 30

        def budget():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise OperationError('Diagnostic deadline exceeded')
            return remaining

        try:
            raw = self.dc('ps', '-a', '--format', 'json', timeout=min(10, budget())).stdout
            try:
                records = json.loads(raw)
                records = records if isinstance(records, list) else [records]
            except ValueError:
                records = [json.loads(line) for line in raw.splitlines() if line.strip()]
            services = [{key.lower(): record.get(key, '') for key in ('Service', 'State', 'Health', 'ExitCode', 'Image')}
                        for record in records if record.get('Service') in ('api', 'worker', 'db', 'redis', 'frontend', 'proxy')]
            running = {row['service'] for row in services if row['state'] == 'running'}
            service = 'api' if 'api' in running else 'worker' if 'worker' in running else None
            if service is None:
                return {'status': 'failed', 'services': services, 'checks': [
                    {'component': name, 'status': 'unknown', 'reason': 'no_running_backend'}
                    for name in ('postgres', 'redis', 'migrations', 'capacity')]}
            arguments = ['--operation', str(uuid.UUID(operation_id))] if operation_id else []
            result = self.dc('exec', '-T', service, 'python', '-m',
                'src.infrastructure.cli.diagnose', *arguments, timeout=budget(), check=False)
            report = json.loads(result.stdout)
            if report.get('status') not in ('ok', 'failed') or not isinstance(report.get('checks'), list):
                raise ValueError()
            report['services'] = services
            report['checks'] = [item for item in report['checks'] if item.get('component') != 'worker']
            if 'worker' in running:
                worker = self.dc('exec', '-T', 'worker', 'python', '-m',
                    'src.infrastructure.cli.diagnose', '--worker-instance', timeout=budget(), check=False)
                report['checks'].extend(item for item in json.loads(worker.stdout)['checks']
                                        if item.get('component') == 'worker')
            else:
                report['checks'].append({'component': 'worker', 'status': 'failed', 'reason': 'not_running'})
            if (not {'api', 'worker', 'db', 'redis', 'frontend', 'proxy'}.issubset(running)
                    or any(item.get('status') == 'failed' for item in report['checks'])):
                report['status'] = 'failed'
            return report
        except (OperationError, ValueError, KeyError, TypeError):
            return {'status': 'failed', 'checks': [
                {'component': 'diagnosis', 'status': 'failed', 'reason': 'diagnostic_unavailable'}]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=('backup', 'restore', 'verify-backup', 'pin', 'unpin', 'accept-update', 'prune', 'disk', 'preflight', 'diagnose'))
    parser.add_argument('--project', required=True)
    parser.add_argument('--runtime', required=True, type=Path)
    parser.add_argument('--release', required=True, type=Path)
    parser.add_argument('--compose-file', action='append', type=Path)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--backup', type=Path)
    parser.add_argument('--source-project')
    parser.add_argument('--reason')
    parser.add_argument('--operation')
    parser.add_argument('--restore-result', type=Path)
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-high-usage', action='store_true', help='Explicit percentage-only override; byte/inode minimums remain mandatory')
    args = parser.parse_args()
    try:
        ops = Operations(args.project, args.runtime, args.release, args.compose_file)
        if args.command in ('backup', 'prune', 'disk') and args.root is None:
            raise OperationError('--root is required')
        if args.command not in ('backup', 'prune', 'disk', 'diagnose') and args.backup is None:
            raise OperationError('--backup is required')
        if args.apply and args.dry_run:
            raise OperationError('Choose either --apply or --dry-run')
        if args.command == 'backup':
            path = ops.backup(args.root,allow_high_usage=args.allow_high_usage); result = {'state':'created','backup':str(path),'backup_id':path.name}
        elif args.command == 'restore':
            result = ops.restore(args.backup,args.source_project)
        elif args.command == 'verify-backup':
            if args.restore_result is None or args.evidence is None:
                raise OperationError('--restore-result and --evidence are required')
            result = ops.verify_backup(args.backup,read_json(args.restore_result),read_json(args.evidence))
        elif args.command in ('pin','unpin'):
            result = ops.pin(args.backup,args.reason,remove=args.command=='unpin')
        elif args.command == 'accept-update': result = ops.accept_update(args.backup, args.reason)
        elif args.command == 'preflight': result = ops.preflight(args.backup)
        elif args.command == 'diagnose': result = ops.diagnose(args.operation)
        elif args.command == 'prune': result = ops.prune(args.root,apply=args.apply)
        else: result = ops.disk(args.root)
        print(json.dumps(result,sort_keys=True))
        return 1 if result.get('status') == 'failed' else 0
    except OperationError as error:
        print(str(error),file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError):
        print('Operation failed; keep maintenance and inspect private local evidence',file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('Operation cancelled; keep maintenance and inspect owned cleanup',file=sys.stderr)
        return 130


if __name__ == '__main__':
    def cancel(_number, _frame):
        raise KeyboardInterrupt()
    signal.signal(signal.SIGTERM, cancel)
    sys.exit(main())
