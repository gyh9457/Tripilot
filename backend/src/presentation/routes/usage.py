from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from src.domain.entities.user import User
from src.infrastructure.model_quota import ModelQuota, get_model_quota
from src.presentation.dependencies import get_current_user

router = APIRouter(prefix="/usage", tags=["usage"])


class UsageOut(BaseModel):
    used: int
    limit: int
    remaining: int
    reset_at: datetime


@router.get("/me", response_model=UsageOut)
async def get_usage(
    user: Annotated[User, Depends(get_current_user)],
    quota: Annotated[ModelQuota, Depends(get_model_quota)],
) -> UsageOut:
    return UsageOut(**await quota.usage(user.id))
