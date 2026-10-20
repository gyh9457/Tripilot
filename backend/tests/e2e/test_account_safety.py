from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.infrastructure.config import settings
from src.infrastructure.persistence.user_repository import SQLModelUserRepository


async def register(client):
    response = await client.post('/api/v1/auth/register', json={'email': 'safety@example.com', 'password': 'password123'})
    assert response.status_code == 201
    return response

async def test_closed_registration_does_not_create_account_or_cookies(client, db_engine, monkeypatch):
    monkeypatch.setattr(settings, 'registration_enabled', False, raising=False)
    response = await client.post('/api/v1/auth/register', json={'email': 'closed@example.com', 'password': 'password123'})
    assert response.status_code == 403
    assert response.json()['error'] == 'registration_closed'
    assert not response.cookies
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        assert await SQLModelUserRepository(session).get_by_email('closed@example.com') is None

async def test_logout_revokes_all_copied_credentials(client):
    response = await register(client)
    cookies = dict(response.cookies)
    assert (await client.post('/api/v1/auth/logout')).status_code == 200
    assert (await client.get('/api/v1/trips', cookies=cookies)).status_code == 401
    assert (await client.post('/api/v1/auth/refresh', cookies=cookies)).status_code == 401
    assert (await client.post('/api/v1/auth/logout')).status_code == 200

async def test_disabled_account_and_restored_old_cookies_rejected(client, db_engine):
    response = await register(client)
    cookies = dict(response.cookies)
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        repo = SQLModelUserRepository(session)
        user = await repo.get_by_email('safety@example.com')
        assert user is not None
        await repo.set_active(user.id, False)
    assert (await client.post('/api/v1/auth/login', json={'email': user.email, 'password':'password123'})).status_code == 401
    assert (await client.post('/api/v1/auth/refresh', cookies=cookies)).status_code == 401
    assert (await client.get('/api/v1/trips', cookies=cookies)).status_code == 401
    async with async_sessionmaker(db_engine, class_=AsyncSession)() as session:
        await SQLModelUserRepository(session).set_active(user.id, True)
    assert (await client.get('/api/v1/trips', cookies=cookies)).status_code == 401
    assert (await client.post('/api/v1/auth/refresh', cookies=cookies)).status_code == 401
    assert (await client.post('/api/v1/auth/login', json={'email': user.email, 'password':'password123'})).status_code == 200

async def test_anonymous_old_parse_rejected_before_model(client):
    response = await client.post('/api/v1/trips/parse', json={'text': '东京旅行'})
    assert response.status_code == 401

async def test_cross_user_resource_permission_matrix(client):
    from uuid import uuid4

    from tests.e2e.test_trip_routes import (
        _create_payload,
        _create_trip,
        _new_conversation,
        _register_and_cookies,
    )
    owner = await _register_and_cookies(client)
    conv = await _new_conversation(client, owner)
    trip = (await _create_trip(client, owner, conv_id=conv)).json()['id']
    other = await _register_and_cookies(client)
    requests = [
        ('GET', f'/api/v1/conversations/{conv}', None),
        ('PATCH', f'/api/v1/conversations/{conv}', {'title': 'stolen'}),
        ('DELETE', f'/api/v1/conversations/{conv}', None),
        ('POST', f'/api/v1/conversations/{conv}/messages', {'role':'user', 'content':'stolen'}),
        ('POST', f'/api/v1/conversations/{conv}/turns', {'message_id':str(uuid4()), 'text':'东京旅行'}),
        ('POST', f'/api/v1/conversations/{conv}/generation/retry', None),
        ('POST', '/api/v1/conversations', {'trip_id':trip}),
        ('POST', '/api/v1/trips', _create_payload(conv)),
        ('GET', f'/api/v1/trips/{trip}', None),
        ('PATCH', f'/api/v1/trips/{trip}', {'baseline_version_id': str(uuid4()), 'status':'GENERATED'}),
        ('DELETE', f'/api/v1/trips/{trip}', None),
        ('GET', f'/api/v1/trips/{trip}/stream', None),
    ]
    queued_before = len(client.queue.jobs)
    for method, path, body in requests:
        response = await client.request(method, path, json=body, cookies=other, headers={"Idempotency-Key": str(uuid4())})
        assert response.status_code == 404, (method, path, response.text)
    assert (await client.get('/api/v1/trips', cookies=other)).json() == []
    assert (await client.get('/api/v1/conversations', cookies=other)).json() == []
    assert len(client.queue.jobs) == queued_before
    assert (await client.get(f'/api/v1/conversations/{conv}', cookies=owner)).json()['messages'] == []
    assert (await client.get(f'/api/v1/trips/{trip}', cookies=owner)).json()['status'] == 'PLANNING'
