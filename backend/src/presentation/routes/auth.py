import os

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.exceptions import InvalidCredentialsError
from src.presentation.dependencies import get_auth_use_cases
from src.presentation.schemas.auth import (
    LoginRequest,
    RegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"


def _set_auth_cookies(response: JSONResponse, access_token: str, refresh_token: str):
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=900,
        path="/api",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=604800,
        path="/api/v1/auth",
    )


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    user = await auth.register(body.email, body.password, body.display_name)
    access, refresh = await auth.login(body.email, body.password)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump(),
        status_code=201,
    )
    _set_auth_cookies(response, access, refresh)
    return response


@router.post("/login")
async def login(
    body: LoginRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    access, refresh = await auth.login(body.email, body.password)
    user = await auth.get_user_from_token(access)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump()
    )
    _set_auth_cookies(response, access, refresh)
    return response


@router.post("/refresh")
async def refresh(
    request: Request,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise InvalidCredentialsError("missing refresh token")
    access = await auth.refresh(refresh_token)
    user = await auth.get_user_from_token(access)
    response = JSONResponse(
        content=UserResponse(
            id=str(user.id), email=user.email, display_name=user.display_name
        ).model_dump()
    )
    response.set_cookie(
        key="access_token",
        value=access,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        max_age=900,
        path="/api",
    )
    return response


@router.post("/logout")
async def logout():
    response = JSONResponse(content={"message": "logged out"})
    response.delete_cookie("access_token", path="/api")
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    return response
