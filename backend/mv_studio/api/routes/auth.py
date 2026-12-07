"""Authentication endpoints: /api/auth/me, /api/auth/login, /api/auth/logout."""

import hmac
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from mv_studio.api.deps import get_app_settings
from mv_studio.config import Settings
from mv_studio.core.auth import (
    SESSION_COOKIE_NAME,
    LoginRateLimiter,
    create_session_token,
    extract_authenticated_user,
    is_https_request,
    resolve_client_ip,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginPayload(BaseModel):
    username: str
    password: str


def _get_limiter(request: Request) -> LoginRateLimiter:
    limiter = getattr(request.app.state, "login_limiter", None)
    if limiter is None:
        limiter = LoginRateLimiter()
        request.app.state.login_limiter = limiter
    return limiter


@router.get("/me")
async def auth_me(
    request: Request,
    settings: Settings = Depends(get_app_settings),
):
    if not settings.auth_enabled:
        return {
            "auth_enabled": False,
            "authenticated": True,
            "username": settings.auth_username,
        }
    user = extract_authenticated_user(request.cookies, settings)
    return {
        "auth_enabled": True,
        "authenticated": user is not None,
        "username": user,
    }


@router.post("/login")
async def auth_login(
    payload: LoginPayload,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
):
    if not settings.auth_enabled:
        return {"authenticated": True, "username": settings.auth_username}

    if not settings.auth_password_hash or not settings.session_secret:
        raise HTTPException(
            status_code=503,
            detail="服务端安全认证尚未配置完整（缺少密码哈希或会话密钥）。",
        )

    limiter = _get_limiter(request)
    client_ip = resolve_client_ip(request.headers, request.client.host if request.client else None)
    if limiter.is_blocked(client_ip):
        raise HTTPException(
            status_code=429,
            detail="登录失败次数过多，请 5 分钟后再试。",
        )

    user_ok = hmac.compare_digest(payload.username.strip(), settings.auth_username)
    pass_ok = verify_password(payload.password, settings.auth_password_hash)
    if not (user_ok and pass_ok):
        limiter.record_failure(client_ip)
        raise HTTPException(status_code=401, detail="用户名或密码错误。")

    limiter.reset(client_ip)
    token = create_session_token(
        username=settings.auth_username,
        secret=settings.session_secret,
        ttl_hours=settings.session_ttl_hours,
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https_request(request.headers, request.url.scheme, settings),
        max_age=settings.session_ttl_hours * 3600,
        path="/",
    )
    return {"authenticated": True, "username": settings.auth_username}


@router.post("/logout")
async def auth_logout(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_app_settings),
):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=is_https_request(request.headers, request.url.scheme, settings),
    )
    return {"authenticated": False}
