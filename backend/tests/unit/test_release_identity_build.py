"""Release commands bake a snapshot identity into the shared backend image."""

import importlib.util
from pathlib import Path

import pytest


@pytest.mark.parametrize("dirty, expected", [
    (False, "a" * 40),
    (True, "a" * 40 + "-snapshot-123456789abc"),
])
def test_backend_build_receives_manifest_service_version(tmp_path, monkeypatch, dirty, expected):
    script = Path(__file__).resolve().parents[3] / "scripts/build-release.py"
    spec = importlib.util.spec_from_file_location("release_identity_builder", script)
    assert spec is not None and spec.loader is not None
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    builds = []

    def snapshot(root, output, **kwargs):
        for service, lock in (("backend", "uv.lock"), ("frontend", "package-lock.json")):
            (output / service).mkdir()
            (output / service / lock).write_text("locked")
            (output / service / "Dockerfile").write_text("FROM pinned")
        return {"revision": "a" * 40, "source_hash": "123456789abc" + "0" * 52, "dirty": dirty}

    def command(*args, capture=False):
        if "build" in args:
            builds.append(args)
        if capture:
            return "sha256:" + "1" * 64 if "inspect" in args else "migration-head"

    monkeypatch.setattr(builder, "snapshot", snapshot)
    monkeypatch.setattr(builder, "command", command)
    manifest = builder.build("linux/amd64", tmp_path / "release", allow_dirty=dirty)
    backend_build = next(args for args in builds if args[-1].endswith("/backend"))
    assert "SERVICE_VERSION=" + expected in backend_build
    assert manifest["service_version"] == expected
