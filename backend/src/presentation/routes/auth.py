from fastapi import APIRouter, Depends

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.presentation.dependencies import get_auth_use_cases
from src.presentation.schemas.auth import (
    LoginRequest,
    RefreshRequest,
    RefreshResponse,
    RegisterRequest,
    TokenResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> dict:
    user = await auth.register(body.email, body.password, body.display_name)
    return {"id": str(user.id), "email": user.email, "display_name": user.display_name}


@router.post("/login", response_model=TokenResponse)
async def login(
    body: LoginRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> TokenResponse:
    access, refresh = await auth.login(body.email, body.password)
    return TokenResponse(access_token=access, refresh_token=refresh)


@router.post("/refresh", response_model=RefreshResponse)
async def refresh(
    body: RefreshRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
) -> RefreshResponse:
    access = await auth.refresh(body.refresh_token)
    return RefreshResponse(access_token=access)