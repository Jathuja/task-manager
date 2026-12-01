from __future__ import annotations

import hashlib
import logging
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import anyio
import bcrypt
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from bson import ObjectId
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jwt import InvalidTokenError

from core.config import Settings, get_settings
from core.database import DatabaseManager, get_db_manager

logger = logging.getLogger(__name__)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="login")
_argon2_hasher = PasswordHasher()

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_PASSWORD_UTF8_BYTES = 512


def utcnow() -> datetime:
    """Return a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a cryptographically random URL-safe token."""
    return secrets.token_urlsafe(nbytes)


def hash_token(raw_token: str) -> str:
    """Return SHA-256 hex digest of an opaque token for safe storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def validate_password_policy(
    password: str, username: Optional[str] = None, email: Optional[str] = None
) -> str:
    """Validate password complexity and length limits without silently truncating."""
    if not isinstance(password, str) or not password or not password.strip():
        raise ValueError("Password cannot be empty or whitespace only.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")
    if len(password) > MAX_PASSWORD_LENGTH or len(password.encode("utf-8")) > MAX_PASSWORD_UTF8_BYTES:
        raise ValueError(f"Password must not exceed {MAX_PASSWORD_LENGTH} characters.")
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        raise ValueError("Password must contain at least one letter and one number.")

    lower_pw = password.lower()
    if username and len(username.strip()) >= 3 and username.strip().lower() in lower_pw:
        raise ValueError("Password must not contain your username.")
    if email and "@" in email:
        local_part = email.split("@", 1)[0].strip().lower()
        if len(local_part) >= 3 and local_part in lower_pw:
            raise ValueError("Password must not contain your email address.")
    return password


def hash_password(password: str) -> str:
    """Hash a password with Argon2id."""
    if not isinstance(password, str) or not password:
        raise ValueError("Password cannot be empty.")
    if len(password.encode("utf-8")) > MAX_PASSWORD_UTF8_BYTES:
        raise ValueError("Password exceeds maximum byte length.")
    return _argon2_hasher.hash(password)


async def hash_password_async(password: str) -> str:
    """Hash a password off the asyncio event loop."""
    return await anyio.to_thread.run_sync(hash_password, password)


def verify_password(plain_password: str, hashed_password: Optional[str]) -> tuple[bool, bool]:
    """Verify plain_password against Argon2id or legacy bcrypt hash.

    Returns (is_valid, needs_rehash). Never raises on empty/malformed hashes
    or bcrypt >72-byte inputs.
    """
    if not plain_password or not hashed_password or not isinstance(hashed_password, str):
        return False, False

    if hashed_password.startswith("$argon2"):
        try:
            _argon2_hasher.verify(hashed_password, plain_password)
        except (VerifyMismatchError, InvalidHashError, ValueError, TypeError):
            return False, False
        needs_rehash = _argon2_hasher.check_needs_rehash(hashed_password)
        return True, needs_rehash

    if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        pw_bytes = plain_password.encode("utf-8")
        # bcrypt 5.0 raises ValueError for inputs > 72 bytes; never truncate or crash
        if len(pw_bytes) > 72:
            return False, False
        try:
            matched = bcrypt.checkpw(pw_bytes, hashed_password.encode("utf-8"))
        except (ValueError, TypeError):
            return False, False
        return matched, matched

    return False, False


async def verify_password_async(
    plain_password: str, hashed_password: Optional[str]
) -> tuple[bool, bool]:
    """Verify a password off the asyncio event loop."""
    return await anyio.to_thread.run_sync(verify_password, plain_password, hashed_password)


def create_access_token(
    *,
    user_id: str,
    username: str,
    session_id: str,
    token_version: int,
    settings: Settings,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT access token with explicit claims."""
    assert settings.jwt_secret_key
    now = utcnow()
    expire = now + (expires_delta or timedelta(minutes=settings.access_token_expire_minutes))
    payload = {
        "sub": user_id,
        "username": username,
        "sid": session_id,
        "tv": token_version,
        "type": "access",
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "iat": now,
        "exp": expire,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings) -> dict[str, Any]:
    """Decode and strictly validate an access JWT."""
    assert settings.jwt_secret_key
    payload = jwt.decode(
        token,
        settings.jwt_secret_key,
        algorithms=[settings.jwt_algorithm],
        issuer=settings.jwt_issuer,
        audience=settings.jwt_audience,
        options={"require": ["exp", "iat", "sub", "username", "sid", "tv", "type", "jti", "iss", "aud"]},
    )
    if payload.get("type") != "access":
        raise InvalidTokenError("Invalid token type")
    return payload


def sanitize_user_doc(user: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive fields from a MongoDB user document before passing to callers."""
    clean = dict(user)
    clean.pop("hashed_password", None)
    return clean


async def authenticate_access_token(
    token: str,
    db: DatabaseManager,
    settings: Settings,
) -> dict[str, Any]:
    """Validate an access JWT against user state and non-revoked session."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = decode_access_token(token, settings)
        user_id = str(payload["sub"])
        username = str(payload["username"])
        session_id = str(payload["sid"])
        token_version = int(payload["tv"])
        obj_id = ObjectId(user_id)
    except (InvalidTokenError, KeyError, ValueError, TypeError):
        raise credentials_exception

    user = await db.users.find_one({"_id": obj_id})
    if user is None:
        raise credentials_exception
    if not user.get("is_active", True):
        raise credentials_exception
    if user.get("username") != username:
        raise credentials_exception
    if int(user.get("token_version", 0)) != token_version:
        raise credentials_exception

    now = utcnow()
    session = await db.sessions.find_one(
        {
            "session_id": session_id,
            "user_id": user_id,
            "revoked_at": None,
            "expires_at": {"$gt": now},
        }
    )
    if session is None:
        raise credentials_exception

    sanitized = sanitize_user_doc(user)
    sanitized["_id_str"] = user_id
    sanitized["_session_id"] = session_id
    return sanitized


def get_app_settings(request: Request) -> Settings:
    """FastAPI dependency returning settings attached to app state or global settings."""
    settings = getattr(request.app.state, "settings", None)
    return settings if settings is not None else get_settings()


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    """FastAPI dependency returning the authenticated, active user document (without password hash)."""
    return await authenticate_access_token(token=token, db=db, settings=settings)
