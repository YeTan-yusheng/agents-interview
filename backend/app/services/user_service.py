import hashlib
import logging
import re
import secrets
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import hash_password_async, verify_password_async
from app.exceptions import (
    AuthError,
    DuplicateUsernameError,
    EmailUnverifiedError,
    InvalidCredentialsError,
)
from app.models.user import EmailCode, User
from app.services.mailer import send_verification_email

logger = logging.getLogger(__name__)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_email(email: str | None) -> str | None:
    if email is None:
        return None
    cleaned = email.strip().lower()
    if not cleaned:
        return None
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 120:
        raise AuthError("邮箱格式不正确")
    return cleaned


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


async def _issue_code(
    db: AsyncSession,
    email: str,
    purpose: str,
    user_id: int | None = None,
) -> str | None:
    cooldown_row = (
        await db.execute(
            text(
                "SELECT TIMESTAMPDIFF(SECOND, created_at, NOW()) AS elapsed "
                "FROM email_codes "
                "WHERE email = :email AND purpose = :purpose "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"email": email, "purpose": purpose},
        )
    ).first()
    if cooldown_row is not None and cooldown_row[0] is not None:
        elapsed = int(cooldown_row[0])
        if 0 <= elapsed < settings.email_code_resend_seconds:
            wait = settings.email_code_resend_seconds - elapsed
            raise AuthError(f"发送过于频繁，请 {wait} 秒后再试", status_code=429)

    raw_code = f"{secrets.randbelow(1_000_000):06d}"
    ttl = max(1, int(settings.email_code_ttl_minutes))
    record = EmailCode(
        user_id=user_id,
        email=email,
        purpose=purpose,
        code_hash=_hash_code(raw_code),
        expires_at=func.timestampadd(text("MINUTE"), ttl, func.now()),
    )
    db.add(record)
    await db.flush()

    sent = await send_verification_email(email, raw_code, purpose)
    return None if sent else raw_code


async def _consume_code(db: AsyncSession, email: str, purpose: str, code: str) -> EmailCode:
    code_hash = _hash_code(code)
    record = await db.scalar(
        select(EmailCode)
        .where(
            EmailCode.email == email,
            EmailCode.purpose == purpose,
            EmailCode.code_hash == code_hash,
            EmailCode.used_at.is_(None),
            EmailCode.expires_at > func.now(),
        )
        .order_by(EmailCode.id.desc())
        .limit(1)
    )
    if record is None:
        raise AuthError("验证码无效或已过期")

    res = await db.execute(
        update(EmailCode)
        .where(EmailCode.id == record.id, EmailCode.used_at.is_(None))
        .values(used_at=func.now())
    )
    if res.rowcount != 1:
        raise AuthError("验证码已被使用，请重新获取")
    return record


async def create_user(
    db: AsyncSession,
    username: str,
    password: str,
    nickname: str = "",
    email: str | None = None,
) -> tuple[User, str | None]:
    norm_email = _normalize_email(email)
    if settings.require_email_verification and not norm_email:
        raise AuthError("注册需要填写邮箱")

    existing = await db.scalar(select(User).where(User.username == username))
    if existing is not None:
        logger.warning("拒绝创建用户，用户名已存在 username=%s", username)
        raise DuplicateUsernameError(username)

    if norm_email:
        email_owner = await db.scalar(select(User).where(User.email == norm_email))
        if email_owner is not None:
            raise AuthError("该邮箱已被注册", status_code=409)

    user = User(
        username=username,
        nickname=nickname.strip()[:40],
        email=norm_email,
        email_verified=not settings.require_email_verification,
        password_hash=await hash_password_async(password),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        logger.warning("并发创建用户冲突 username=%s", username)
        raise DuplicateUsernameError(username)

    dev_code: str | None = None
    if settings.require_email_verification and norm_email:
        dev_code = await _issue_code(db, norm_email, "register", user_id=user.id)

    await db.commit()
    await db.refresh(user)
    logger.info("用户创建成功 username=%s id=%s", username, user.id)
    return user, dev_code


async def verify_login(db: AsyncSession, account: str, password: str) -> User:
    key = account.strip()
    user = await db.scalar(
        select(User).where(or_(User.username == key, User.email == key.lower()))
    )
    if user is None or not await verify_password_async(password, user.password_hash):
        logger.warning("登录失败 account=%s", key)
        raise InvalidCredentialsError()

    if settings.require_email_verification and not user.email_verified:
        raise EmailUnverifiedError()

    logger.info("登录成功 username=%s id=%s", user.username, user.id)
    return user


async def verify_email_code(db: AsyncSession, email: str, code: str) -> None:
    norm_email = _normalize_email(email)
    if not norm_email:
        raise AuthError("请填写邮箱")
    await _consume_code(db, norm_email, "register", code)
    user = await db.scalar(select(User).where(User.email == norm_email))
    if user is None:
        raise AuthError("账号不存在")
    user.email_verified = True
    await db.commit()


async def resend_code(db: AsyncSession, email: str, purpose: str) -> str | None:
    norm_email = _normalize_email(email)
    if not norm_email:
        raise AuthError("请填写邮箱")
    user = await db.scalar(select(User).where(User.email == norm_email))
    if user is None:
        raise AuthError("该邮箱未注册")
    if purpose == "register" and user.email_verified:
        raise AuthError("该邮箱已完成验证")
    dev_code = await _issue_code(db, norm_email, purpose, user_id=user.id)
    await db.commit()
    return dev_code


async def request_password_reset(db: AsyncSession, email: str) -> str | None:
    norm_email = _normalize_email(email)
    if not norm_email:
        raise AuthError("请填写邮箱")
    user = await db.scalar(select(User).where(User.email == norm_email))
    if user is None:
        raise AuthError("该邮箱未注册")
    dev_code = await _issue_code(db, norm_email, "reset", user_id=user.id)
    await db.commit()
    return dev_code


async def reset_password(db: AsyncSession, email: str, code: str, new_password: str) -> None:
    norm_email = _normalize_email(email)
    if not norm_email:
        raise AuthError("请填写邮箱")
    await _consume_code(db, norm_email, "reset", code)
    user = await db.scalar(select(User).where(User.email == norm_email))
    if user is None:
        raise AuthError("账号不存在")
    user.password_hash = await hash_password_async(new_password)
    user.token_epoch = int(getattr(user, "token_epoch", 0)) + 1
    await db.commit()


async def change_password(
    db: AsyncSession,
    user: User,
    old_password: str,
    new_password: str,
) -> User:
    if not await verify_password_async(old_password, user.password_hash):
        raise AuthError("原密码不正确")
    if old_password == new_password:
        raise AuthError("新密码不能与原密码相同")
    user.password_hash = await hash_password_async(new_password)
    user.token_epoch = int(getattr(user, "token_epoch", 0)) + 1
    await db.commit()
    await db.refresh(user)
    return user


async def update_profile(db: AsyncSession, user: User, nickname: str) -> User:
    user.nickname = nickname.strip()[:40]
    await db.commit()
    await db.refresh(user)
    return user


async def get_user(db: AsyncSession, user_id: int) -> User | None:
    user = await db.execute(select(User).where(User.id == user_id))
    return user.scalar_one_or_none()


