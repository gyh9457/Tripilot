from uuid import UUID

from fastapi import APIRouter, Depends, Response

from src.domain.entities.user import User
from src.presentation.dependencies import get_current_user, get_planning_operation_use_cases

router = APIRouter(prefix="/operations", tags=["operations"])


@router.get("/{operation_id}")
async def operation_status(operation_id: UUID, user: User = Depends(get_current_user), planning=Depends(get_planning_operation_use_cases)):  # noqa: B008 - FastAPI resolves these dependency declarations.
    op = await planning.operations.get(operation_id, user.id)
    return _status(op)


def _status(op):
    return {"operation_id": str(op.operation_id), "state": op.state,
        **({"trip_id": str(op.trip_id)} if op.trip_id else {}),
        **({"run_id": str(op.run_id)} if op.run_id else {}),
        **({"revision": op.revision} if op.revision else {}),
        **({"result_version_id": str(op.result_version_id)} if op.result_version_id else {}),
        **({"no_change": op.no_change} if op.revision or op.no_change else {}),
        **({"error": {"code": op.error["error"], "message": op.error["message"]}} if op.error else {})}


@router.post("/{operation_id}/cancel")
async def cancel_operation(operation_id: UUID, response: Response, user: User = Depends(get_current_user), planning=Depends(get_planning_operation_use_cases)):  # noqa: B008 - FastAPI dependency declarations.
    from src.domain.interfaces.planning_operations import ACTIVE_STATES
    op = await planning.cancel(operation_id, user.id)
    response.status_code = 202 if op.state in ACTIVE_STATES else 200
    return _status(op)
