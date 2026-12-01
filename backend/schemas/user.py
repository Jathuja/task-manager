from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from core.security import validate_password_policy
from schemas.auth import normalize_email


class UserResponse(BaseModel):
    username: str
    email: EmailStr
    full_name: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    profile_picture_url: Optional[str] = None
    email_verified: bool = False
    pending_email: Optional[EmailStr] = None
    auth_provider: str = "local"


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: Optional[str] = Field(default=None, max_length=64)
    email: Optional[EmailStr] = None
    old_password: Optional[str] = Field(default=None, max_length=256)
    password: Optional[str] = Field(default=None, max_length=128)
    full_name: Optional[str] = Field(default=None, max_length=120)
    role: Optional[str] = Field(default=None, max_length=80)
    department: Optional[str] = Field(default=None, max_length=80)
    profile_picture_url: Optional[str] = Field(default=None, max_length=512)

    @field_validator("email", mode="after")
    @classmethod
    def normalize_new_email(cls, value: Optional[EmailStr]) -> Optional[str]:
        if value is None:
            return None
        return normalize_email(str(value))

    @field_validator("full_name", "role", "department", "profile_picture_url", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Expected string value.")
        stripped = value.strip()
        return stripped if stripped else None

    @field_validator("password")
    @classmethod
    def check_new_password(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return validate_password_policy(value)
