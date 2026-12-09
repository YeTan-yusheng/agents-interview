import logging
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.user import User
from app.exceptions import DuplicateUsernameError, InvalidCredentialsError
from app.core.security import hash_password_async, verify_password_async


logger = logging.getLogger(__name__)


async def create_user(db: AsyncSession, username: str, password: str) -> User:
    existing = await db.scalar(select(User).where(User.username == username))

    if existing is not None:
        logger.warning("拒绝创建用户，用户名已存在 username=%s", username)
        raise DuplicateUsernameError(username)

    user = User(username=username, password_hash=await hash_password_async(password))
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        logger.warning("并发创建用户冲突 username=%s", username)
        raise DuplicateUsernameError(username)
    await db.refresh(user)
    logger.info("用户创建成功 username=%s id=%s", username, user.id)
    return user


async def verify_login(db: AsyncSession, username: str, password: str) -> User:
    user = await db.scalar(select(User).where(User.username == username))
    if user is None or not await verify_password_async(password, user.password_hash):
        logger.warning("登录失败 username=%s", username)
        raise InvalidCredentialsError()

    logger.info("登录成功 username=%s id=%s", username, user.id)
    return user


async def get_user(db: AsyncSession, user_id: int) -> User | None:
    user = await db.execute(select(User).where(User.id == user_id))
    return user.scalar_one_or_none()


