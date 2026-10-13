"""Exercise orchestration boundaries without touching Docker or existing services."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def runner():
    path = Path(__file__).resolve().parents[3] / "scripts/browser_e2e.py"
    assert path.exists(), "browser E2E orchestrator has not been implemented"
    spec = importlib.util.spec_from_file_location("browser_e2e_runner", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_child_environment_discards_real_credentials(runner, tmp_path, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "must-not-inherit")
    monkeypatch.setenv("AMAP_MCP_KEY", "must-not-inherit")
    monkeypatch.setenv("DATABASE_URL", "must-not-inherit")
    monkeypatch.setenv("HTTP_PROXY", "must-not-inherit")
    ports = {"pg": 41001, "redis": 41002, "fake": 41003, "api": 41004, "frontend": 41005}
    env = runner.child_environment("abc123", ports, tmp_path)
    assert env["APP_ENV"] == "test"
    assert env["REGISTRATION_ENABLED"] == "false"
    assert env["NEXT_PUBLIC_REGISTRATION_ENABLED"] == "false"
    assert env["MODEL_USER_DAILY_LIMIT"] == "1000"
    assert env["MODEL_GLOBAL_DAILY_LIMIT"] == "5000"
    assert env["LLM_API_KEY"] == "e2e-only"
    assert env["AMAP_MCP_KEY"] == "e2e-only"
    assert env["DATABASE_URL"].endswith(":41001/tripilot_e2e_abc123")
    assert env["NEXT_PUBLIC_API_URL"] == "http://127.0.0.1:41004/api/v1"
    assert "HTTP_PROXY" not in env
    assert "must-not-inherit" not in env.values()


def test_child_environment_disables_system_proxy_lookup(runner, tmp_path):
    ports = {"pg": 41001, "redis": 41002, "fake": 41003, "api": 41004, "frontend": 41005}
    env = runner.child_environment("abc123", ports, tmp_path)
    assert env.get("NO_PROXY") == "*"


def test_private_env_is_rejected_without_removing_it(runner, tmp_path):
    (tmp_path / "frontend").mkdir()
    private = tmp_path / "frontend/.env.production.local"
    private.write_text("PRIVATE=value")
    with pytest.raises(RuntimeError, match="Private environment"):
        runner.check_private_env(tmp_path)
    assert private.read_text() == "PRIVATE=value"


def test_env_examples_are_allowed(runner, tmp_path):
    (tmp_path / ".env.example").write_text("example")
    runner.check_private_env(tmp_path)


def test_readiness_does_not_accept_dead_process(runner):
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait()
    with pytest.raises(RuntimeError, match="exited"):
        runner.wait_ready(lambda: True, [child], "worker", timeout=0.1)


def test_cleanup_stops_only_owned_processes(runner, tmp_path):
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    owned = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True,
    )
    resources = runner.Resources(tmp_path)
    resources.processes.append(owned)
    try:
        resources.cleanup()
        assert owned.poll() is not None
        assert unrelated.poll() is None
    finally:
        unrelated.terminate()
        unrelated.wait()


def test_caught_network_violation_still_fails(runner, tmp_path):
    (tmp_path / "network-violations.jsonl").write_text('{"reason":"blocked"}\n')
    with pytest.raises(RuntimeError, match="network"):
        runner.check_diagnostics(tmp_path, {"violations": []})


def test_disappearing_process_does_not_skip_other_cleanup(runner, tmp_path, monkeypatch):
    alive = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"], start_new_session=True,
    )
    gone = subprocess.Popen([sys.executable, "-c", "pass"], start_new_session=True)
    gone.wait()
    # Reproduce the real poll/kill race: process vanished after poll returned None.
    monkeypatch.setattr(gone, "poll", lambda: None)
    resources = runner.Resources(tmp_path)
    resources.processes.extend([alive, gone])
    log = (tmp_path / "owned.log").open("w")
    resources.logs.append(log)
    try:
        resources.cleanup()
        assert alive.poll() is not None
        assert log.closed
    finally:
        if alive.poll() is None:
            alive.terminate()
            alive.wait()
        log.close()


def test_unknown_fake_request_still_fails(runner, tmp_path):
    with pytest.raises(RuntimeError, match="protocol"):
        runner.check_diagnostics(tmp_path, {"violations": ["unknown request"]})
