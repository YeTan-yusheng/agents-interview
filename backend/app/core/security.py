import asyncio
import bcrypt
from datetime import datetime, timezone, timedelta
import jwt
from app.core.config import settings


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


async def hash_password_async(plain: str) -> str:
    """将同步 CPU 密集的 bcrypt 哈希放到线程池，避免阻塞 FastAPI 事件循环。"""
    return await asyncio.to_thread(hash_password, plain)


async def verify_password_async(plain: str, hashed: str) -> bool:
    """将同步 CPU 密集的 bcrypt 校验放到线程池，避免阻塞 FastAPI 事件循环。"""
    return await asyncio.to_thread(verify_password, plain, hashed)


def create_access_token(user_id: int, epoch: int = 0) -> str:
    payload = {
        "sub": str(user_id),
        "ep": epoch,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token_payload(token: str) -> tuple[int, int] | None:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return int(payload["sub"]), int(payload.get("ep", 0))
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None


def decode_access_token(token: str) -> int | None:
    decoded = decode_access_token_payload(token)
    return decoded[0] if decoded is not None else None
