"""Release snapshots must exclude secrets and retain version attribution."""
import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / 'scripts/build-release.py'

def load_builder():
    assert SCRIPT.exists(), 'release builder has not been implemented'
    spec = importlib.util.spec_from_file_location('release_builder', SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def repository(tmp_path):
    subprocess.run(['git', 'init', '-q', str(tmp_path)], check=True)
    for name in ('backend', 'frontend'):
        directory = tmp_path / name
        directory.mkdir()
        (directory / 'source.txt').write_text('version one')
    subprocess.run(['git', '-C', str(tmp_path), 'add', '.'], check=True)
    subprocess.run(['git', '-C', str(tmp_path), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'baseline'], check=True)
    return tmp_path


def test_private_files_never_enter_snapshot(tmp_path):
    builder = load_builder()
    repo = repository(tmp_path / 'repo')
    (repo / 'backend/.env').write_text('SECRET=synthetic-private-value')
    output = tmp_path / 'snapshot'
    builder.snapshot(repo, output, allow_dirty=True)
    assert not (output / 'backend/.env').exists()
    assert (output / 'backend/source.txt').read_text() == 'version one'


def test_dirty_checkout_requires_explicit_development_opt_in(tmp_path):
    builder = load_builder()
    repo = repository(tmp_path / 'repo')
    (repo / 'frontend/source.txt').write_text('unreviewed change')
    with pytest.raises(ValueError, match='dirty'):
        builder.snapshot(repo, tmp_path / 'snapshot', allow_dirty=False)


def test_modified_sources_have_distinct_snapshot_identity(tmp_path):
    builder = load_builder()
    repo = repository(tmp_path / 'repo')
    first = builder.snapshot(repo, tmp_path / 'first', allow_dirty=False)
    (repo / 'frontend/source.txt').write_text('version two')
    second = builder.snapshot(repo, tmp_path / 'second', allow_dirty=True)
    assert first['revision'] == second['revision']
    assert first['source_hash'] != second['source_hash']
    assert second['dirty'] is True


def test_build_refuses_reusing_old_release_directory(tmp_path):
    builder = load_builder()
    output = tmp_path / 'release'
    output.mkdir()
    (output / 'release.json').write_text('old successful release')
    with pytest.raises(ValueError, match='output directory'):
        builder.build('linux/amd64', output)


def test_building_second_architecture_does_not_replace_first_release_tag(tmp_path, monkeypatch):
    builder = load_builder()
    refs = []

    def source(_root, output, **_kwargs):
        for service, lock in (('backend', 'uv.lock'), ('frontend', 'package-lock.json')):
            (output / service).mkdir()
            (output / service / 'Dockerfile').write_text('FROM pinned')
            (output / service / lock).write_text('locked')
        return {'revision': 'abc123', 'source_hash': 'same-source', 'dirty': False}

    def docker(*args, capture=False):
        if 'build' in args:
            refs.append(args[args.index('--tag') + 1])
        if capture:
            return 'sha256:' + '1' * 64 if 'inspect' in args else 'migration-head'

    monkeypatch.setattr(builder, 'snapshot', source)
    monkeypatch.setattr(builder, 'command', docker)
    builder.build('linux/amd64', tmp_path / 'amd64')
    builder.build('linux/arm64', tmp_path / 'arm64')
    assert len(set(refs)) == 4, 'the second architecture must not clobber first-release refs'
