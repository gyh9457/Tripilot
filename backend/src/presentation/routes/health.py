from fastapi import APIRouter
from fastapi.responses import JSONResponse

from src.infrastructure.readiness import check_dependencies

router = APIRouter(prefix="/health", tags=["health"])


@router.get("")
async def health() -> dict:
    return {"status": "ok"}

@router.get("/ready")
async def ready() -> JSONResponse:
    try:
        await check_dependencies()
    except Exception:  # noqa: BLE001 - suppress credential-bearing driver errors
        return JSONResponse({"status": "unavailable"}, status_code=503)
    return JSONResponse({"status": "ready"})
