from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from jose import ExpiredSignatureError

from src.application.use_cases.auth_use_cases import AuthUseCases
from src.domain.exceptions import (
    InvalidCredentialsError,
    InvalidTokenError,
    RegistrationClosedError,
    ResetTokenError,
)
from src.infrastructure.config import settings
from src.infrastructure.rate_limits import RedisRateLimiter, rate_key
from src.presentation.dependencies import get_auth_use_cases, get_rate_limiter
from src.presentation.schemas.auth import (
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])

COOKIE_SECURE = settings.cookie_secure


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
    if not settings.registration_enabled:
        raise RegistrationClosedError("注册暂未开放，请联系管理员")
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
    request: Request,
    limiter: RedisRateLimiter = Depends(get_rate_limiter),
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    ip = request.client.host if request.client else "unknown"
    await limiter.check([
        (rate_key("login-ip", ip), settings.login_ip_per_minute),
        (rate_key("login-email-ip", body.email.strip().lower() + "|" + ip),
         settings.login_email_ip_per_minute),
    ])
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
    response: Response,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise InvalidCredentialsError("missing refresh token")
    try:
        access = await auth.refresh(refresh_token)
    except InvalidTokenError:
        # 失效/被篡改/旧格式令牌：清掉 cookie 强制重新登录，避免反复重试。
        response = JSONResponse(
            status_code=401,
            content={"error": "invalid_token", "message": "会话已失效，请重新登录"},
        )
        response.delete_cookie("access_token", path="/api")
        response.delete_cookie("refresh_token", path="/api/v1/auth")
        return response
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
async def logout(request: Request, auth: AuthUseCases = Depends(get_auth_use_cases)):
    await auth.logout(request.cookies.get("access_token"), request.cookies.get("refresh_token"))
    response = JSONResponse(content={"message": "logged out"})
    response.delete_cookie("access_token", path="/api")
    response.delete_cookie("refresh_token", path="/api/v1/auth")
    return response


@router.post("/forgot-password")
async def forgot_password(
    body: ForgotPasswordRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    # 防邮箱枚举：任意邮箱均返回 200，不区分账号是否存在。
    await auth.request_password_reset(body.email)
    return {"message": "若该邮箱已注册，重置链接已发送"}


@router.post("/reset-password")
async def reset_password(
    body: ResetPasswordRequest,
    auth: AuthUseCases = Depends(get_auth_use_cases),
):
    try:
        await auth.reset_password(body.token, body.password)
    except ExpiredSignatureError:
        raise ResetTokenError("链接已过期") from None
    except InvalidTokenError:
        # type 不符 / 篡改 / 用户不存在：统一视为「链接无效」。
        raise ResetTokenError("链接无效") from None
    return {"message": "密码已重置，请重新登录"}
