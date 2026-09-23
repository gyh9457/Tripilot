from fastapi.testclient import TestClient

import src.presentation.app as app_module


def test_health_response_exposes_current_trace_id(monkeypatch):
    """Removing the header would prevent users from reporting a trace directly."""
    expected = "a" * 32
    monkeypatch.setattr(app_module, "current_trace_id", lambda: expected)

    response = TestClient(app_module.create_app()).get("/api/v1/health")

    assert response.headers["X-Trace-Id"] == expected
