"""Safety and report contracts for the isolated concurrency command."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def runner():
    path = ROOT / "scripts/verify-concurrency.py"
    assert path.exists(), "Missing isolated concurrency verification entrypoint"
    spec = importlib.util.spec_from_file_location("concurrency_runner", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_environment_does_not_forward_credentials_or_proxy(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_API_KEY", "private-key-not-forwarded")
    monkeypatch.setenv("HTTP_PROXY", "http://unexpected.invalid")
    monkeypatch.setenv("DATABASE_URL", "postgresql://unexpected.invalid/prod")
    ports = {
        "pg": 55401,
        "redis": 56301,
        "fake": 58101,
        "api": 58102,
        "api2": 58103,
        "frontend": 58104,
    }
    env = runner().environment("abcdef123456", ports, tmp_path)
    assert env["LLM_API_KEY"] == "e2e-only"
    assert "HTTP_PROXY" not in env
    assert env["DATABASE_URL"].endswith(":55401/tripilot_e2e_abcdef123456")
    assert set(env["E2E_ALLOWED_PORTS"].split(",")) == {str(v) for v in ports.values()}


def test_environment_refuses_duplicate_or_privileged_ports(tmp_path):
    with pytest.raises(ValueError):
        runner().environment("abcdef123456", {"pg": 5432, "redis": 5432}, tmp_path)
    with pytest.raises(ValueError):
        runner().environment("abcdef123456", {"pg": 80}, tmp_path)


def test_report_keeps_rejections_and_unfinished_in_denominator():
    report = runner().summarize(
        [
            {"status": 201, "seconds": 1, "result": "succeeded"},
            {"status": 503, "seconds": 2, "error": "system_capacity_exceeded"},
            {"status": 200, "seconds": 3, "result": "failed"},
            {"status": 200, "seconds": 4, "result": "unfinished"},
        ]
    )
    assert report["requests"] == 4
    assert report["success_rate"] == 0.25
    assert report["rejection_rate"] == 0.25
    assert report["accepted_failure_rate"] == 0.25
    assert report["unfinished_rate"] == 0.25
    assert report["rejections"] == {"system_capacity_exceeded": 1}
    assert report["api_latency_seconds"]["p50"] == 2.5
