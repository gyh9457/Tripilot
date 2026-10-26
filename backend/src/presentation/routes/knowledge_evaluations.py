from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from src.application.use_cases.knowledge_evaluation_use_cases import KnowledgeEvaluationUseCases
from src.domain.entities.user import User
from src.presentation.dependencies import (
    get_evaluation_access,
    get_evaluation_use_cases,
    require_evaluation_admin,
)
from src.presentation.schemas.knowledge_evaluation import ReviewRequest

router = APIRouter(prefix='/internal/knowledge-evals', tags=['internal-knowledge-evals'])



@router.get('/access')
def access(allowed: Annotated[bool, Depends(get_evaluation_access)]) -> dict:
    return {'allowed': allowed}


@router.get('/runs')
def list_runs(_user: Annotated[User, Depends(require_evaluation_admin)],
              cases: Annotated[KnowledgeEvaluationUseCases, Depends(get_evaluation_use_cases)]) -> dict:
    return {'runs': cases.list_runs()}


@router.get('/runs/{run_id}')
def get_run(run_id: UUID, _user: Annotated[User, Depends(require_evaluation_admin)],
            cases: Annotated[KnowledgeEvaluationUseCases, Depends(get_evaluation_use_cases)]) -> dict:
    try:
        return cases.get_run(str(run_id))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Evaluation run not found') from None


@router.get('/runs/{run_id}/compare/{baseline_id}')
def compare(run_id: UUID, baseline_id: UUID,
            _user: Annotated[User, Depends(require_evaluation_admin)],
            cases: Annotated[KnowledgeEvaluationUseCases, Depends(get_evaluation_use_cases)]) -> dict:
    try:
        return cases.compare(str(run_id), str(baseline_id))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail='Evaluation run not found') from None


@router.put('/runs/{run_id}/reviews/{row_index}')
def save_review(run_id: UUID, row_index: int, body: ReviewRequest,
                user: Annotated[User, Depends(require_evaluation_admin)],
                cases: Annotated[KnowledgeEvaluationUseCases, Depends(get_evaluation_use_cases)]) -> dict:
    try:
        return cases.save_review(str(run_id), row_index, str(user.id),
                                 body.judgments.model_dump(exclude_unset=True), body.notes)
    except (FileNotFoundError, IndexError):
        raise HTTPException(status_code=404, detail='Evaluation run or row not found') from None
