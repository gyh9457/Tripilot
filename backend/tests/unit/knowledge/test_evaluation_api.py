from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient

from src.domain.entities.user import User
from src.infrastructure.config import settings
from src.infrastructure.evaluations.repository import FileKnowledgeEvaluationRepository
from src.presentation.dependencies import get_current_user
from src.presentation.routes.knowledge_evaluations import router


@pytest.mark.asyncio
async def test_api_authorization_and_review_validation(tmp_path, monkeypatch):
    app = FastAPI()
    app.include_router(router, prefix='/api/v1')
    user = User(email='reviewer@example.com', hashed_password='unused')
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(settings, 'knowledge_eval_report_dir', str(tmp_path))
    monkeypatch.setattr(settings, 'knowledge_eval_admin_user_ids', '')
    run = FileKnowledgeEvaluationRepository(tmp_path).publish({'cases': [{}]})
    base = '/api/v1/internal/knowledge-evals'
    async with AsyncClient(transport=ASGITransport(app=app), base_url='http://test') as client:
        assert (await client.get(base+'/access')).json() == {'allowed': False}
        assert (await client.get(base+'/runs')).status_code == 403
        assert (await client.put(base+f"/runs/{run['id']}/reviews/0", json={'judgments': {}})).status_code == 403
        monkeypatch.setattr(settings, 'knowledge_eval_admin_user_ids', str(user.id))
        assert (await client.get(base+'/access')).json() == {'allowed': True}
        assert len((await client.get(base+'/runs')).json()['runs']) == 1
        assert (await client.get(base+'/runs/not-a-uuid')).status_code == 422
        assert (await client.get(base+f'/runs/{uuid4()}')).status_code == 404
        url = base+f"/runs/{run['id']}/reviews/0"
        response = await client.put(url, json={'judgments': {'rules_satisfied': False}, 'notes': 'rule failed'})
        assert response.status_code == 200
        assert response.json()['reviewer_id'] == str(user.id)
        assert (await client.put(url, json={'judgments': {'rules_satisfied': 'true'}})).status_code == 422
        assert (await client.put(url, json={'judgments': {}, 'reviewer_id': str(uuid4())})).status_code == 422
        assert (await client.put(url[:-1]+'1', json={'judgments': {}})).status_code == 404
        monkeypatch.setattr(settings, 'knowledge_eval_admin_user_ids', str(user.id)+',invalid')
        assert (await client.get(base+'/runs')).status_code == 403
        def unauthenticated():
            raise HTTPException(401, 'Unauthorized')
        app.dependency_overrides[get_current_user] = unauthenticated
        assert (await client.get(base+'/access')).status_code == 401
