from datetime import datetime
from typing import Literal
from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    username: str = Field(min_length=2, max_length=20, pattern=r"^\w+$", examples=["zhangsan"])
    password: str = Field(min_length=6, max_length=72, examples=["password123"])
    nickname: str = Field(default="", max_length=40)
    email: str | None = Field(default=None, max_length=120)


class UserLogin(BaseModel):
    username: str
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    nickname: str = ""
    email: str | None = None
    email_verified: bool = True
    created_at: datetime

    model_config = {"from_attributes": True}


class UserRegisterOut(UserOut):
    verification_required: bool = False
    dev_code: str | None = None


class UserUpdate(BaseModel):
    nickname: str = Field(min_length=0, max_length=40)


class EmailVerifyIn(BaseModel):
    email: str
    code: str = Field(min_length=6, max_length=6)


class ResendCodeIn(BaseModel):
    email: str
    purpose: Literal["register", "reset"] = "register"


class ForgotPasswordIn(BaseModel):
    email: str


class ResetPasswordIn(BaseModel):
    email: str
    code: str = Field(min_length=6, max_length=6)
    new_password: str = Field(min_length=6, max_length=72)


class ChangePasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=6, max_length=72)


class AuthConfigOut(BaseModel):
    require_email_verification: bool


class CodeSentOut(BaseModel):
    sent: bool = True
    dev_code: str | None = None


class TokenOut(BaseModel):
    access_token: str = Field(examples=["token123456"])
    token_type: str = "bearer"
