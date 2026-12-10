from fastapi.security import OAuth2PasswordBearer
from fastapi import Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.db import get_db
from app.core.security import decode_access_token_payload
from app.models.user import User
from app.services import user_service

# FastAPI 的声明，本应用的 token 从 /users/token 接口获取
# OAuth2PasswordBearer 自动从请求头解析 Bearer xxx
oauth_scheme = OAuth2PasswordBearer(tokenUrl="/api/users/token", auto_error=False)


def get_client_ip(request: Request) -> str:
    """提取客户端真实 IP（配合 uvicorn --proxy-headers）。"""
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


async def get_current_user(
        token: str = Depends(oauth_scheme),
        db: AsyncSession = Depends(get_db)
) -> User:
    if token is None:
        raise HTTPException(status_code=401, detail="未登录")

    decoded = decode_access_token_payload(token)
    if decoded is None:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    user_id, token_epoch = decoded
    user = await user_service.get_user(db, user_id)

    if user is None:
        raise HTTPException(status_code=404, detail="用户不存在")

    if int(getattr(user, "token_epoch", 0)) != token_epoch:
        raise HTTPException(status_code=401, detail="登录凭证已失效，请重新登录")

    return user


async def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.username.lower() not in settings.admin_usernames_set:
        raise HTTPException(status_code=403, detail="无管理员权限")
    return user
