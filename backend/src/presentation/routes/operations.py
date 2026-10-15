from uuid import UUID

from fastapi import APIRouter, Depends

from src.domain.entities.user import User
from src.presentation.dependencies import get_current_user, get_planning_operation_use_cases

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("/{operation_id}")
async def operation_status(operation_id: UUID, user: User = Depends(get_current_user), planning=Depends(get_planning_operation_use_cases)):  # noqa: B008 - FastAPI resolves these dependency declarations.
    op = await planning.operations.get(operation_id, user.id)
    return {"operation_id": str(op.operation_id), "state": op.state,
        **({"trip_id": str(op.trip_id)} if op.trip_id else {}),
        **({"run_id": str(op.run_id)} if op.run_id else {}),
        **({"error": {"code": op.error["error"], "message": op.error["message"]}} if op.error else {})}
