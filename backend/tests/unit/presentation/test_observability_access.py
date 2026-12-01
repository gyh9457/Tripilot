from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.domain.exceptions import InvalidTokenError
from src.infrastructure.config import settings
from src.presentation.app import create_app
from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter
from src.presentation.routes import auth as auth_routes


@pytest.fixture
def monitor_client(monkeypatch):
    monkeypatch.setattr(settings, 'observability_public_enabled', True)
    monkeypatch.setattr(auth_routes, 'COOKIE_SECURE', True)
    app = create_app()
    auth = AsyncMock()
    auth.login.return_value = ('trip-access', 'trip-refresh')
    auth.refresh.return_value = 'renewed-access'
    auth.get_user_from_token.return_value = AsyncMock(id=uuid4(), email='demo@example.com', display_name=None)
    app.dependency_overrides[get_auth_use_cases] = lambda: auth
    limiter = AsyncMock()
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    return TestClient(app, base_url='https://tripilot.test', follow_redirects=False), auth


def test_observability_login_and_logout_set_only_scoped_cookies(monitor_client):
    client, _ = monitor_client
    headers = {'Origin': settings.allowed_origins[0]}
    login = client.post('/api/v1/auth/login', json={'email': 'demo@example.com', 'password': 'test-password'},
                        headers=headers)
    assert login.status_code == 200
    monitor = [value for value in login.headers.get_list('set-cookie') if value.startswith('tripilot_observability=')]
    assert len(monitor) == 2
    for path in ('/grafana/', '/jaeger/'):
        assert any(f'Path={path}' in value and 'HttpOnly' in value and 'Secure' in value for value in monitor)

    logout = client.post('/api/v1/auth/logout', headers=headers)
    assert logout.status_code == 200
    cleared = [value for value in logout.headers.get_list('set-cookie') if value.startswith('tripilot_observability=')]
    assert len(cleared) == 2 and all('Max-Age=0' in value for value in cleared)


def test_observability_access_checks_the_tripilot_session(monitor_client):
    client, auth = monitor_client
    path = '/api/v1/auth/observability/access'
    assert client.get(path, headers={'X-Tripilot-User': 'admin'}).status_code == 401
    response = client.get(path, headers={'Cookie': 'access_token=trip-access', 'X-Tripilot-User': 'admin'})
    assert response.status_code == 204
    assert response.headers['X-Tripilot-User'] == f'tripilot-{auth.get_user_from_token.return_value.id}'

    auth.get_user_from_token.side_effect = InvalidTokenError('expired')
    assert client.get(path, headers={'Cookie': 'access_token=trip-access'}).status_code == 401


def test_observability_session_redirects_without_second_login(monitor_client, monkeypatch):
    client, auth = monitor_client
    path = '/api/v1/auth/observability/session/jaeger'
    assert client.get(path).headers['location'] == '/login'
    auth.get_user_from_token.side_effect = InvalidTokenError('expired')
    response = client.get(path, headers={'Cookie': 'access_token=expired; refresh_token=trip-refresh'})
    assert response.status_code == 303
    assert response.headers['location'] == '/jaeger/'
    assert any(value.startswith('tripilot_observability=renewed-access') for value in response.headers.get_list('set-cookie'))
    auth.refresh.assert_awaited_once_with('trip-refresh')

    monkeypatch.setattr(settings, 'observability_public_enabled', False)
    assert client.get(path).status_code == 404
