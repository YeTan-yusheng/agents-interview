from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_client_ip, get_current_user
from app.core import throttle
from app.core.config import settings
from app.core.db import get_db
from app.core.security import create_access_token
from app.exceptions import EmailUnverifiedError, InvalidCredentialsError
from app.models.user import User
from app.schemas.user import (
    AuthConfigOut,
    ChangePasswordIn,
    CodeSentOut,
    EmailVerifyIn,
    ForgotPasswordIn,
    ResendCodeIn,
    ResetPasswordIn,
    TokenOut,
    UserCreate,
    UserLogin,
    UserOut,
    UserRegisterOut,
    UserUpdate,
)
from app.services import user_service

router = APIRouter(prefix="/users", tags=["users"])


def _check_login_throttle(ip: str, account: str) -> tuple[str, str]:
    ip_key = f"login:ip:{ip}"
    acc_ip_key = f"login:acc_ip:{account.strip().lower()}:{ip}"
    window = float(settings.auth_rate_window_sec)
    limit = settings.auth_rate_max_attempts
    for key, cap in ((ip_key, limit * 3), (acc_ip_key, limit)):
        retry_after = throttle.blocked_for(key, limit=cap, window_sec=window)
        if retry_after > 0:
            raise HTTPException(
                status_code=429,
                detail=f"登录尝试过多，请 {int(retry_after) + 1} 秒后再试",
            )
    return ip_key, acc_ip_key


@router.get("/config", response_model=AuthConfigOut, summary="获取认证公开配置")
async def auth_config() -> AuthConfigOut:
    return AuthConfigOut(require_email_verification=settings.require_email_verification)


@router.post(
    "",
    response_model=UserRegisterOut,
    status_code=201,
    summary="注册用户",
    responses={409: {"description": "用户名或邮箱已存在"}},
)
async def register(
    payload: UserCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> UserRegisterOut:
    """用户名全局唯一，密码经 bcrypt 哈希后存储，响应中不包含密码字段"""
    throttle.hit(
        f"reg:ip:{get_client_ip(request)}",
        limit=settings.auth_rate_max_attempts,
        window_sec=float(settings.auth_rate_window_sec),
        message="注册请求过于频繁，请稍后再试",
    )
    user, dev_code = await user_service.create_user(
        db,
        payload.username,
        payload.password,
        nickname=payload.nickname,
        email=payload.email,
    )
    out = UserOut.model_validate(user)
    return UserRegisterOut(
        **out.model_dump(),
        verification_required=settings.require_email_verification,
        dev_code=dev_code,
    )


@router.post("/verify-email", summary="验证注册邮箱验证码")
async def verify_email(
    payload: EmailVerifyIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    throttle.hit(
        f"verify:ip:{get_client_ip(request)}",
        limit=settings.auth_rate_max_attempts * 2,
        window_sec=float(settings.auth_rate_window_sec),
        message="验证请求过于频繁，请稍后再试",
    )
    await user_service.verify_email_code(db, payload.email, payload.code)
    return {"verified": True}


@router.post("/resend-code", response_model=CodeSentOut, summary="重发邮箱验证码")
async def resend_code(
    payload: ResendCodeIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> CodeSentOut:
    throttle.hit(
        f"code:ip:{get_client_ip(request)}",
        limit=settings.auth_rate_max_attempts,
        window_sec=float(settings.auth_rate_window_sec),
        message="验证码请求过于频繁，请稍后再试",
    )
    dev_code = await user_service.resend_code(db, payload.email, payload.purpose)
    return CodeSentOut(sent=True, dev_code=dev_code)


@router.post(
    "/login",
    response_model=TokenOut,
    summary="登录用户",
    responses={401: {"description": "用户名或密码错误"}},
)
async def login(
    payload: UserLogin,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenOut:
    """登录用户，支持用户名或邮箱登录，返回访问令牌"""
    ip_key, acc_ip_key = _check_login_throttle(get_client_ip(request), payload.username)
    try:
        user = await user_service.verify_login(db, payload.username, payload.password)
    except InvalidCredentialsError:
        throttle.record(ip_key)
        throttle.record(acc_ip_key)
        raise
    except EmailUnverifiedError:
        raise
    throttle.clear(acc_ip_key)
    return TokenOut(access_token=create_access_token(user.id, user.token_epoch))


@router.post(
    "/token",
    response_model=TokenOut,
    summary="获取访问令牌，表单格式，供/docs的Authorize使用",
    responses={401: {"description": "用户名或密码错误"}},
)
async def login_for_token(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db),
) -> TokenOut:
    """与/login接口相同，但按 OAuth2 规范接收表单字段，专供 Swagger Authorize 调用。"""
    ip_key, acc_ip_key = _check_login_throttle(get_client_ip(request), form.username)
    try:
        user = await user_service.verify_login(db, form.username, form.password)
    except InvalidCredentialsError:
        throttle.record(ip_key)
        throttle.record(acc_ip_key)
        raise
    throttle.clear(acc_ip_key)
    return TokenOut(access_token=create_access_token(user.id, user.token_epoch))


@router.post("/password/forgot", response_model=CodeSentOut, summary="申请找回密码验证码")
async def forgot_password(
    payload: ForgotPasswordIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> CodeSentOut:
    throttle.hit(
        f"forgot:ip:{get_client_ip(request)}",
        limit=settings.auth_rate_max_attempts,
        window_sec=float(settings.auth_rate_window_sec),
        message="找回密码请求过于频繁，请稍后再试",
    )
    dev_code = await user_service.request_password_reset(db, payload.email)
    return CodeSentOut(sent=True, dev_code=dev_code)


@router.post("/password/reset", summary="通过邮箱验证码重置密码")
async def reset_password(
    payload: ResetPasswordIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, bool]:
    throttle.hit(
        f"reset:ip:{get_client_ip(request)}",
        limit=settings.auth_rate_max_attempts,
        window_sec=float(settings.auth_rate_window_sec),
        message="重置密码请求过于频繁，请稍后再试",
    )
    await user_service.reset_password(db, payload.email, payload.code, payload.new_password)
    return {"reset": True}


@router.post("/password/change", response_model=TokenOut, summary="修改当前账号密码并刷新令牌")
async def change_password(
    payload: ChangePasswordIn,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TokenOut:
    user = await user_service.change_password(
        db, current_user, payload.old_password, payload.new_password
    )
    return TokenOut(access_token=create_access_token(user.id, user.token_epoch))


@router.get(
    "/me",
    response_model=UserOut,
    summary="获取当前登录信息",
    responses={404: {"description": "用户不存在"}},
)
async def read_me(current_user: User = Depends(get_current_user)) -> UserOut:
    """获取当前登录用户的信息"""
    return current_user


@router.patch("/me", response_model=UserOut, summary="更新当前用户昵称")
async def update_me(
    payload: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    return await user_service.update_profile(db, current_user, payload.nickname)
