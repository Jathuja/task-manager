from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from core.security import validate_password_policy

USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,30}[A-Za-z0-9]$")
RESERVED_USERNAMES = {
    "all",
    "admin",
    "administrator",
    "system",
    "root",
    "me",
    "null",
    "undefined",
    "support",
    "security",
}


def normalize_email(value: str) -> str:
    return value.strip().lower()


class UserCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(..., min_length=3, max_length=32)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_RE.match(cleaned) or ".." in cleaned:
            raise ValueError(
                "Username must be 3-32 characters of letters, numbers, '.', '_' or '-', "
                "starting and ending with an alphanumeric character."
            )
        if cleaned.lower() in RESERVED_USERNAMES:
            raise ValueError("This username is reserved.")
        return cleaned

    @field_validator("email", mode="after")
    @classmethod
    def normalize_user_email(cls, value: EmailStr) -> str:
        return normalize_email(str(value))

    @model_validator(mode="after")
    def validate_password(self) -> UserCreate:
        validate_password_policy(self.password, username=self.username, email=str(self.email))
        return self


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None


class RefreshTokenRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: Optional[str] = Field(default=None, min_length=16, max_length=512)


class LogoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    refresh_token: Optional[str] = Field(default=None, min_length=16, max_length=512)
    revoke_all: bool = False


class ForgotPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email", mode="after")
    @classmethod
    def normalize_req_email(cls, value: EmailStr) -> str:
        return normalize_email(str(value))


class ResetPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=256)
    new_password: str = Field(..., min_length=8, max_length=128)

    @field_validator("token")
    @classmethod
    def strip_token(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Reset token is required.")
        return cleaned

    @field_validator("new_password")
    @classmethod
    def check_password(cls, value: str) -> str:
        return validate_password_policy(value)


class VerifyEmailRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token: str = Field(..., min_length=16, max_length=256)

    @field_validator("token")
    @classmethod
    def strip_token(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Verification token is required.")
        return cleaned


class ResendVerificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr

    @field_validator("email", mode="after")
    @classmethod
    def normalize_req_email(cls, value: EmailStr) -> str:
        return normalize_email(str(value))


class GoogleHandoffExchangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(..., min_length=16, max_length=256)


class GoogleMobileAuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_token: str = Field(..., min_length=20, max_length=8192)


class GoogleLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_token: str = Field(..., min_length=20, max_length=8192)


class GoogleAuthStatusResponse(BaseModel):
    configured: bool
    client_id: Optional[str] = None
