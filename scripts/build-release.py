#!/usr/bin/env python3
"""Build immutable local release images from an explicit source snapshot."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args]).decode().strip()


def snapshot(root, output, *, allow_dirty=False):
    dirty = bool(git(root, 'status', '--porcelain'))
    if dirty and not allow_dirty:
        raise ValueError('dirty checkout: commit reviewed changes first; --allow-dirty is development-only')
    revision = git(root, 'rev-parse', 'HEAD')
    names = subprocess.check_output(['git', '-C', str(root), 'ls-files', '--cached', '--others', '--exclude-standard', '-z']).decode().split('\0')
    digest = hashlib.sha256()
    for name in sorted(set(names)):
        path = Path(name)
        if not name or path.parts[0] not in ('backend', 'frontend'):
            continue
        if any(part in ('node_modules', '.venv', '.next', '__pycache__', 'test-results') for part in path.parts):
            continue
        if any(part.startswith('.env') and part != '.env.example' for part in path.parts):
            continue
        if path.suffix in ('.pem', '.key', '.crt'):
            continue
        source = root / path
        if not source.is_file():
            continue
        if source.is_symlink():
            raise ValueError(f'symlinks are not accepted in build snapshot: {name}')
        data = source.read_bytes()
        digest.update(name.encode() + b'\0' + data + b'\0')
        target = output / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        shutil.copymode(source, target)
    return {'revision': revision, 'source_hash': digest.hexdigest(), 'dirty': dirty}


def command(*args, capture=False):
    result = subprocess.run(args, check=True, text=True, stdout=subprocess.PIPE if capture else None)
    return result.stdout.strip() if capture else None


def build(platform, output, *, allow_dirty=False, save=False):
    if platform not in ('linux/amd64', 'linux/arm64'):
        raise ValueError('platform must be linux/amd64 or linux/arm64')
    if output.exists() and any(output.iterdir()):
        raise ValueError("output directory must be empty; use a new directory for each release")
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='tripilot-release-') as directory:
        context = Path(directory)
        metadata = snapshot(ROOT, context, allow_dirty=allow_dirty)
        version = metadata['revision']
        if metadata['dirty']:
            version += '-snapshot-' + metadata['source_hash'][:12]
        images = {}
        for service in ('backend', 'frontend'):
            ref = f'tripilot/{service}:{version}-{platform.split("/")[-1]}'
            args = ['docker', 'buildx', 'build', '--load', '--platform', platform, '--tag', ref,
                    '--label', f'org.opencontainers.image.revision={metadata["revision"]}',
                    '--label', f'io.tripilot.source-hash={metadata["source_hash"]}',
                    '--label', f'io.tripilot.dirty={str(metadata["dirty"]).lower()}']
            if service == 'backend':
                args += ['--build-arg', f'SERVICE_VERSION={version}']
            if service == 'frontend':
                args += ['--build-arg', 'NEXT_PUBLIC_API_URL=/api/v1',
                         '--build-arg', 'NEXT_PUBLIC_REGISTRATION_ENABLED=false']
            command(*args, str(context / service))
            images[service] = {'ref': ref, 'image_id': command('docker', 'image', 'inspect', '--format', '{{.Id}}', ref, capture=True)}
        heads = command('docker', 'run', '--rm', '--platform', platform, '--network', 'none', images['backend']['image_id'],
                        'python', '-c', 'from alembic.config import Config; from alembic.script import ScriptDirectory; print(",".join(sorted(ScriptDirectory.from_config(Config("alembic.ini")).get_heads())))', capture=True)
        manifest = {**metadata, 'service_version': version, 'platform': platform, 'images': images,
                    'public_build_config': {'NEXT_PUBLIC_API_URL': '/api/v1', 'NEXT_PUBLIC_REGISTRATION_ENABLED': 'false'},
                    'migration_heads': heads.split(','),
                    'lock_files': {name: hashlib.sha256((context / name).read_bytes()).hexdigest() for name in ('backend/uv.lock', 'frontend/package-lock.json')},
                    'base_images': sorted(set(re.findall(r'[a-zA-Z0-9./:-]+@sha256:[0-9a-f]{64}', ''.join((context / service / 'Dockerfile').read_text() for service in ('backend', 'frontend')))))}
        if save:
            command('docker', 'save', '--output', str(output / 'images.tar'), *(item['ref'] for item in images.values()))
        (output / 'release.json').write_text(json.dumps(manifest, indent=2) + '\n')
        # Local immutable IDs survive docker save/load; a registry is optional.
        (output / 'images.env').write_text('BACKEND_IMAGE=' + images['backend']['image_id'] + '\nFRONTEND_IMAGE=' + images['frontend']['image_id'] + '\n')
        print(f'Release recorded: {output / "release.json"}')
        return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', default='linux/amd64')
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--allow-dirty', action='store_true', help='Local development snapshots only; never a reviewed production release')
    parser.add_argument('--save', action='store_true', help='Export images.tar for transfer without a registry')
    args = parser.parse_args()
    try:
        build(args.platform, args.output.resolve(), allow_dirty=args.allow_dirty, save=args.save)
    except (ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(str(error)) from None


if __name__ == '__main__':
    main()
