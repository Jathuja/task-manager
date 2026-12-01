from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import uuid
from datetime import timedelta, timezone
from typing import Any, Callable, Optional
from urllib.parse import urlencode

import anyio
import httpx
from bson import ObjectId
from fastapi import HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core.config import Settings
from core.database import DatabaseManager
from core.exceptions import ConflictError, ServiceUnavailableError
from core.security import (
    _argon2_hasher,
    create_access_token,
    generate_opaque_token,
    hash_password_async,
    hash_token,
    sanitize_user_doc,
    utcnow,
    validate_password_policy,
    verify_password_async,
)
from schemas.auth import Token, UserCreate
from services.email_service import EmailService
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)

# Valid Argon2id hash generated once at import for constant-time unknown-username check
_DUMMY_HASH = _argon2_hasher.hash("dummy-constant-time-mitigation")
MAX_PREVIOUS_REFRESH_HASHES = 50

GoogleIdTokenVerifier = Callable[[str, str | list[str] | None], dict[str, Any]]


def default_google_id_token_verifier(
    token: str, audience: str | list[str] | None = None
) -> dict[str, Any]:
    """Verify Google OIDC ID token signature, issuer, audience, and expiry."""
    request = google_requests.Request()
    if isinstance(audience, list):
        # Verify signature first without audience, then strictly check audience membership
        claims = google_id_token.verify_oauth2_token(token, request)
        if claims.get("aud") not in set(audience):
            raise ValueError("Token has wrong audience.")
    else:
        claims = google_id_token.verify_oauth2_token(token, request, audience=audience)

    if claims.get("iss") not in {"https://accounts.google.com", "accounts.google.com"}:
        raise ValueError("Invalid Google token issuer.")
    return claims


def user_to_response(user: dict[str, Any]) -> dict[str, Any]:
    return {
        "username": user["username"],
        "email": user["email"],
        "full_name": user.get("full_name"),
        "role": user.get("role"),
        "department": user.get("department"),
        "profile_picture_url": user.get("profile_picture_url"),
        "email_verified": bool(user.get("email_verified", False)),
        "pending_email": user.get("pending_email"),
        "auth_provider": user.get("auth_provider", "local"),
    }


def _pkce_challenge(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _sanitize_username_base(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("._-")
    if len(cleaned) < 3:
        cleaned = f"user_{cleaned}" if cleaned else "user"
    return cleaned[:24]


async def _issue_session_tokens(
    db: DatabaseManager,
    settings: Settings,
    user: dict[str, Any],
) -> Token:
    now = utcnow()
    user_id = str(user["_id"])
    session_id = uuid.uuid4().hex
    family_id = uuid.uuid4().hex
    raw_refresh = generate_opaque_token(48)
    refresh_hash = hash_token(raw_refresh)
    token_version = int(user.get("token_version", 0))

    await db.sessions.insert_one(
        {
            "session_id": session_id,
            "family_id": family_id,
            "user_id": user_id,
            "username": user["username"],
            "refresh_token_hash": refresh_hash,
            "previous_refresh_hashes": [],
            "token_version": token_version,
            "created_at": now,
            "last_used_at": now,
            "expires_at": now + timedelta(days=settings.refresh_token_expire_days),
            "revoked_at": None,
            "revoked_reason": None,
        }
    )

    access_token = create_access_token(
        user_id=user_id,
        username=user["username"],
        session_id=session_id,
        token_version=token_version,
        settings=settings,
    )
    return Token(
        access_token=access_token,
        token_type="bearer",
        refresh_token=raw_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


async def _create_auth_token(
    db: DatabaseManager,
    *,
    purpose: str,
    user_id: Optional[str],
    expires_delta: timedelta,
    metadata: Optional[dict[str, Any]] = None,
    invalidate_prior_for_user: bool = False,
) -> str:
    now = utcnow()
    if invalidate_prior_for_user and user_id is not None:
        await db.auth_tokens.update_many(
            {"purpose": purpose, "user_id": user_id, "used_at": None},
            {"$set": {"used_at": now}},
        )

    raw_token = generate_opaque_token(32)
    doc: dict[str, Any] = {
        "token_hash": hash_token(raw_token),
        "purpose": purpose,
        "user_id": user_id,
        "created_at": now,
        "expires_at": now + expires_delta,
        "used_at": None,
    }
    if metadata:
        doc["metadata"] = metadata
    await db.auth_tokens.insert_one(doc)
    return raw_token


async def _consume_auth_token(
    db: DatabaseManager,
    *,
    raw_token: str,
    purposes: list[str],
) -> Optional[dict[str, Any]]:
    now = utcnow()
    return await db.auth_tokens.find_one_and_update(
        {
            "token_hash": hash_token(raw_token),
            "purpose": {"$in": purposes},
            "used_at": None,
            "expires_at": {"$gt": now},
        },
        {"$set": {"used_at": now}},
        return_document=ReturnDocument.AFTER,
    )


async def register_user(
    db: DatabaseManager,
    email_service: EmailService,
    settings: Settings,
    payload: UserCreate,
) -> dict[str, Any]:
    existing_username = await db.users.find_one({"username": payload.username})
    if existing_username:
        raise ConflictError("Username already registered.")
    existing_email = await db.users.find_one(
        {"$or": [{"email": payload.email}, {"pending_email": payload.email}]}
    )
    if existing_email:
        raise ConflictError("Email already registered.")

    if settings.require_email_verification_on_login and not email_service.is_configured:
        raise ServiceUnavailableError(
            "Registration requires email verification, but email delivery is currently disabled."
        )

    hashed_password = await hash_password_async(payload.password)
    now_iso = utcnow().isoformat()
    new_user: dict[str, Any] = {
        "username": payload.username,
        "email": payload.email,
        "hashed_password": hashed_password,
        "full_name": None,
        "role": None,
        "department": None,
        "profile_picture_url": None,
        "profile_picture_filename": None,
        "auth_provider": "local",
        "email_verified": False,
        "legacy_unverified": False,
        "pending_email": None,
        "token_version": 0,
        "is_active": True,
        "created_at": now_iso,
    }

    try:
        result = await db.users.insert_one(new_user)
    except DuplicateKeyError as exc:
        raise ConflictError("Username or email already registered.") from exc

    user_id = str(result.inserted_id)
    new_user["_id"] = result.inserted_id

    if email_service.is_configured:
        raw_token = await _create_auth_token(
            db,
            purpose="email_verification",
            user_id=user_id,
            expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
            metadata={"target_email": payload.email},
        )
        verify_link = f"{settings.frontend_url}/verify-email?token={raw_token}"
        try:
            await email_service.send_verification_email(
                to_email=payload.email,
                username=payload.username,
                verify_link=verify_link,
                expires_hours=settings.email_verification_token_expire_hours,
            )
        except Exception:
            # Roll back newly created user/token so failed email delivery does not strand registration
            await db.auth_tokens.delete_many({"user_id": user_id, "purpose": "email_verification"})
            await db.users.delete_one({"_id": result.inserted_id})
            raise

    logger.info("Registered new user username=%s", payload.username)
    return user_to_response(new_user)


async def authenticate_with_password(
    db: DatabaseManager,
    settings: Settings,
    *,
    username: str,
    password: str,
) -> Token:
    cleaned_username = username.strip()
    user = await db.users.find_one({"username": cleaned_username}) if cleaned_username else None

    if user is None:
        # Constant-time mitigation against username timing oracle
        await verify_password_async(password or "invalid", _DUMMY_HASH)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    hashed_pw = user.get("hashed_password")
    is_valid, needs_rehash = await verify_password_async(password, hashed_pw)
    if not is_valid or not user.get("is_active", True):
        logger.warning("Failed login attempt for username=%s", cleaned_username)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if needs_rehash:
        try:
            upgraded_hash = await hash_password_async(password)
            await db.users.update_one({"_id": user["_id"]}, {"$set": {"hashed_password": upgraded_hash}})
        except Exception as exc:
            logger.warning("Non-fatal password hash upgrade failure: %s", type(exc).__name__)

    if (
        settings.require_email_verification_on_login
        and not user.get("email_verified", False)
        and not user.get("legacy_unverified", False)
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email address is not verified. Please verify your email before logging in.",
        )

    logger.info("Successful password login username=%s", user["username"])
    return await _issue_session_tokens(db, settings, user)


async def refresh_session_tokens(
    db: DatabaseManager,
    settings: Settings,
    ws_manager: ConnectionManager,
    *,
    raw_refresh_token: str,
) -> Token:
    if not raw_refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_hash = hash_token(raw_refresh_token)
    now = utcnow()

    session = await db.sessions.find_one({"refresh_token_hash": token_hash})
    if session is None:
        # Check for rotated token reuse (replay attack) in bounded session slice OR TTL-backed history
        compromised_meta: Optional[dict[str, Any]] = None
        compromised = await db.sessions.find_one({"previous_refresh_hashes": token_hash})
        if compromised is not None:
            compromised_meta = {
                "family_id": compromised["family_id"],
                "username": compromised.get("username"),
            }
        else:
            rotated_record = await db.auth_tokens.find_one(
                {"token_hash": token_hash, "purpose": "rotated_refresh"}
            )
            if rotated_record is not None:
                meta = rotated_record.get("metadata") or {}
                if meta.get("family_id"):
                    compromised_meta = {
                        "family_id": meta["family_id"],
                        "username": meta.get("username"),
                    }

        if compromised_meta is not None:
            await db.sessions.update_many(
                {"family_id": compromised_meta["family_id"], "revoked_at": None},
                {"$set": {"revoked_at": now, "revoked_reason": "refresh_token_reuse_detected"}},
            )
            if compromised_meta.get("username"):
                await ws_manager.close_user_connections(
                    str(compromised_meta["username"]),
                    code=4001,
                    reason="Session revoked due to token reuse",
                )
            logger.warning(
                "Refresh token reuse detected for user=%s; revoked token family",
                compromised_meta.get("username"),
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or revoked refresh token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    expires_at = session["expires_at"]
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if session.get("revoked_at") is not None or expires_at <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has expired or been revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await db.users.find_one({"_id": ObjectId(session["user_id"])})
    if user is None or not user.get("is_active", True):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is unavailable",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if int(user.get("token_version", 0)) != int(session.get("token_version", 0)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session invalidated by security update",
            headers={"WWW-Authenticate": "Bearer"},
        )

    new_refresh = generate_opaque_token(48)
    new_hash = hash_token(new_refresh)
    rotated = await db.sessions.find_one_and_update(
        {
            "_id": session["_id"],
            "refresh_token_hash": token_hash,
            "revoked_at": None,
            "expires_at": {"$gt": now},
        },
        {
            "$set": {
                "refresh_token_hash": new_hash,
                "last_used_at": now,
                "expires_at": now + timedelta(days=settings.refresh_token_expire_days),
            },
            "$push": {
                "previous_refresh_hashes": {
                    "$each": [token_hash],
                    "$slice": -MAX_PREVIOUS_REFRESH_HASHES,
                }
            },
        },
        return_document=ReturnDocument.AFTER,
    )
    if rotated is None:
        # Concurrent refresh race on same token -> revoke family
        await db.sessions.update_many(
            {"family_id": session["family_id"], "revoked_at": None},
            {"$set": {"revoked_at": now, "revoked_reason": "concurrent_refresh_conflict"}},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token conflict; session revoked",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Persist rotated token hash in TTL-indexed auth_tokens so >50 rotations remain replay-detectable
    # without unbounded growth in the sessions document.
    await db.auth_tokens.update_one(
        {"token_hash": token_hash},
        {
            "$setOnInsert": {
                "token_hash": token_hash,
                "purpose": "rotated_refresh",
                "user_id": session["user_id"],
                "created_at": now,
                "expires_at": rotated["expires_at"],
                "used_at": now,
                "metadata": {
                    "family_id": session["family_id"],
                    "session_id": session["session_id"],
                    "username": session["username"],
                },
            }
        },
        upsert=True,
    )

    access_token = create_access_token(
        user_id=str(user["_id"]),
        username=user["username"],
        session_id=session["session_id"],
        token_version=int(user.get("token_version", 0)),
        settings=settings,
    )
    return Token(
        access_token=access_token,
        token_type="bearer",
        refresh_token=new_refresh,
        expires_in=settings.access_token_expire_minutes * 60,
    )


async def revoke_sessions(
    db: DatabaseManager,
    ws_manager: ConnectionManager,
    *,
    user_id: str,
    username: str,
    session_id: Optional[str] = None,
    refresh_token: Optional[str] = None,
    revoke_all: bool = False,
    reason: str = "logout",
) -> None:
    now = utcnow()
    if revoke_all:
        await db.sessions.update_many(
            {"user_id": user_id, "revoked_at": None},
            {"$set": {"revoked_at": now, "revoked_reason": reason}},
        )
        await ws_manager.close_user_connections(username, code=4001, reason="Logged out")
        return

    criteria: list[dict[str, Any]] = []
    if session_id:
        criteria.append({"session_id": session_id, "user_id": user_id})
    if refresh_token:
        criteria.append({"refresh_token_hash": hash_token(refresh_token), "user_id": user_id})

    if criteria:
        await db.sessions.update_many(
            {"$or": criteria, "revoked_at": None},
            {"$set": {"revoked_at": now, "revoked_reason": reason}},
        )
        await ws_manager.close_user_connections(username, code=4001, reason="Logged out")


async def request_password_reset(
    db: DatabaseManager,
    email_service: EmailService,
    settings: Settings,
    *,
    email: str,
) -> None:
    if not email_service.is_configured:
        raise ServiceUnavailableError("Password recovery email delivery is currently disabled.")

    user = await db.users.find_one({"email": email})
    if user is None or not user.get("is_active", True):
        return

    # Do not enable password-based login on Google-only accounts via recovery
    if not user.get("hashed_password") and user.get("google_id"):
        logger.info("Ignored password reset for Google-only account username=%s", user["username"])
        return

    # Do not allow newly registered unverified accounts to bypass email verification via reset
    if not user.get("email_verified", False) and not user.get("legacy_unverified", False):
        logger.info("Ignored password reset for unverified account username=%s", user["username"])
        return

    user_id = str(user["_id"])
    raw_token = await _create_auth_token(
        db,
        purpose="password_reset",
        user_id=user_id,
        expires_delta=timedelta(minutes=settings.password_reset_token_expire_minutes),
        invalidate_prior_for_user=True,
    )
    reset_link = f"{settings.frontend_url}/reset-password?token={raw_token}"
    await email_service.send_password_reset_email(
        to_email=user["email"],
        username=user["username"],
        reset_link=reset_link,
        expires_minutes=settings.password_reset_token_expire_minutes,
    )


async def reset_password(
    db: DatabaseManager,
    ws_manager: ConnectionManager,
    *,
    raw_token: str,
    new_password: str,
) -> None:
    token_doc = await _consume_auth_token(db, raw_token=raw_token, purposes=["password_reset"])
    if token_doc is None or not token_doc.get("user_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token",
        )

    user = await db.users.find_one({"_id": ObjectId(token_doc["user_id"])})
    if user is None or not user.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    if not user.get("hashed_password") and user.get("google_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Password reset is not available for Google-only accounts",
        )

    try:
        validate_password_policy(new_password, username=user.get("username"), email=user.get("email"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)) from exc

    new_hash = await hash_password_async(new_password)
    now = utcnow()
    user_id_str = str(user["_id"])

    async def _apply_reset(session: Any) -> None:
        await db.users.update_one(
            {"_id": user["_id"]},
            {"$set": {"hashed_password": new_hash}, "$inc": {"token_version": 1}},
            session=session,
        )
        await db.sessions.update_many(
            {"user_id": user_id_str, "revoked_at": None},
            {"$set": {"revoked_at": now, "revoked_reason": "password_reset"}},
            session=session,
        )

    await db.run_in_transaction(_apply_reset)
    await ws_manager.close_user_connections(user["username"], code=4001, reason="Password was reset")
    logger.info("Password reset completed and sessions revoked for username=%s", user["username"])


async def verify_email(db: DatabaseManager, *, raw_token: str) -> dict[str, Any]:
    token_doc = await _consume_auth_token(
        db, raw_token=raw_token, purposes=["email_verification", "email_change"]
    )
    if token_doc is None or not token_doc.get("user_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification token",
        )

    user = await db.users.find_one({"_id": ObjectId(token_doc["user_id"])})
    if user is None or not user.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    now_iso = utcnow().isoformat()
    purpose = token_doc["purpose"]
    metadata = token_doc.get("metadata") or {}

    if purpose == "email_change":
        target_email = metadata.get("target_email")
        if not target_email or user.get("pending_email") != target_email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Verification token no longer matches pending email change",
            )
        cross_conflict = await db.users.find_one(
            {
                "_id": {"$ne": user["_id"]},
                "$or": [{"email": target_email}, {"pending_email": target_email}],
            }
        )
        if cross_conflict is not None:
            raise ConflictError("This email address is already registered.")
        try:
            updated = await db.users.find_one_and_update(
                {"_id": user["_id"], "pending_email": target_email},
                {
                    "$set": {
                        "email": target_email,
                        "pending_email": None,
                        "email_verified": True,
                        "legacy_unverified": False,
                        "email_verified_at": now_iso,
                    }
                },
                return_document=ReturnDocument.AFTER,
            )
        except DuplicateKeyError as exc:
            raise ConflictError("This email address is already registered.") from exc
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Verification token no longer matches pending email change",
            )
        return sanitize_user_doc(updated)

    updated = await db.users.find_one_and_update(
        {"_id": user["_id"]},
        {
            "$set": {
                "email_verified": True,
                "legacy_unverified": False,
                "email_verified_at": now_iso,
            }
        },
        return_document=ReturnDocument.AFTER,
    )
    assert updated is not None
    return sanitize_user_doc(updated)


async def resend_verification(
    db: DatabaseManager,
    email_service: EmailService,
    settings: Settings,
    *,
    email: str,
) -> None:
    if not email_service.is_configured:
        raise ServiceUnavailableError("Verification email delivery is currently disabled.")

    user = await db.users.find_one({"$or": [{"email": email}, {"pending_email": email}]})
    if user is None or not user.get("is_active", True):
        return

    user_id = str(user["_id"])
    if user.get("pending_email") == email:
        raw_token = await _create_auth_token(
            db,
            purpose="email_change",
            user_id=user_id,
            expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
            metadata={"target_email": email},
            invalidate_prior_for_user=True,
        )
        target_email = email
    elif not user.get("email_verified", False) and user.get("email") == email:
        raw_token = await _create_auth_token(
            db,
            purpose="email_verification",
            user_id=user_id,
            expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
            metadata={"target_email": email},
            invalidate_prior_for_user=True,
        )
        target_email = email
    else:
        return

    verify_link = f"{settings.frontend_url}/verify-email?token={raw_token}"
    await email_service.send_verification_email(
        to_email=target_email,
        username=user["username"],
        verify_link=verify_link,
        expires_hours=settings.email_verification_token_expire_hours,
    )


def _resolve_google_callback_url(settings: Settings) -> str:
    candidate = f"{settings.frontend_url}/auth/callback"
    if candidate in settings.allowed_auth_callback_urls:
        return candidate
    if settings.allowed_auth_callback_urls:
        return settings.allowed_auth_callback_urls[0]
    return candidate


async def create_google_authorization_url(
    db: DatabaseManager,
    settings: Settings,
    *,
    tx_token: Optional[str] = None,
) -> str:
    if not settings.is_google_oauth_configured:
        raise ServiceUnavailableError("Google OAuth is not configured.")

    assert settings.google_client_id and settings.google_redirect_uri
    state = generate_opaque_token(32)
    nonce = generate_opaque_token(32)
    code_verifier = generate_opaque_token(48)
    metadata: dict[str, Any] = {
        "nonce_hash": hash_token(nonce),
        "code_verifier": code_verifier,
    }
    if tx_token:
        metadata["tx_hash"] = hash_token(tx_token)

    await db.auth_tokens.insert_one(
        {
            "token_hash": hash_token(state),
            "purpose": "google_oauth_state",
            "user_id": None,
            "created_at": utcnow(),
            "expires_at": utcnow() + timedelta(seconds=settings.oauth_state_expire_seconds),
            "used_at": None,
            "metadata": metadata,
        }
    )

    params = {
        "response_type": "code",
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "scope": "openid email profile",
        "state": state,
        "nonce": nonce,
        "code_challenge": _pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    return f"https://accounts.google.com/o/oauth2/v2/auth?{urlencode(params)}"


async def _resolve_existing_google_account(
    db: DatabaseManager,
    *,
    candidate_user: dict[str, Any],
    google_sub: str,
    normalized_email: str,
    full_name: Optional[str],
    picture_url: Optional[str],
) -> dict[str, Any]:
    """Validate an existing account found by google_id or email without unsafe silent linking."""
    stored_google_id = candidate_user.get("google_id")
    if stored_google_id != google_sub:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "An account with this email already exists. Sign in with your password and "
                "link Google from your account settings."
            ),
        )

    if not candidate_user.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled.")

    updates: dict[str, Any] = {}
    if not candidate_user.get("profile_picture_url") and picture_url:
        updates["profile_picture_url"] = picture_url
    if not candidate_user.get("full_name") and full_name:
        updates["full_name"] = full_name

    # Never verify a stored PlanNex email that differs from the verified Google claim email
    stored_email = str(candidate_user.get("email", "")).strip().lower()
    if stored_email == normalized_email and not candidate_user.get("email_verified"):
        updates["email_verified"] = True
        updates["legacy_unverified"] = False

    if updates:
        await db.users.update_one({"_id": candidate_user["_id"]}, {"$set": updates})
        candidate_user.update(updates)
    return candidate_user


async def _find_or_create_google_user(
    db: DatabaseManager,
    *,
    google_sub: str,
    email: str,
    email_verified: bool,
    full_name: Optional[str],
    picture_url: Optional[str],
) -> dict[str, Any]:
    if not email_verified:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Google account email must be verified.",
        )

    normalized_email = email.strip().lower()
    user = await db.users.find_one({"google_id": google_sub})
    if user is not None:
        return await _resolve_existing_google_account(
            db,
            candidate_user=user,
            google_sub=google_sub,
            normalized_email=normalized_email,
            full_name=full_name,
            picture_url=picture_url,
        )

    # Check if an account owns or claims this email; if it already belongs to the SAME google_sub
    # (concurrent first-time sign-in race), resolve it safely instead of returning 409.
    existing_email_user = await db.users.find_one(
        {"$or": [{"email": normalized_email}, {"pending_email": normalized_email}]}
    )
    if existing_email_user is not None:
        if (
            str(existing_email_user.get("email", "")).strip().lower() != normalized_email
            and existing_email_user.get("google_id") != google_sub
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An account with this email already exists.",
            )
        return await _resolve_existing_google_account(
            db,
            candidate_user=existing_email_user,
            google_sub=google_sub,
            normalized_email=normalized_email,
            full_name=full_name,
            picture_url=picture_url,
        )

    base = _sanitize_username_base(normalized_email.split("@", 1)[0])
    now_iso = utcnow().isoformat()

    for attempt in range(6):
        candidate = (
            base
            if attempt == 0 and not await db.users.find_one({"username": base})
            else f"{base[:20]}_{secrets.token_hex(3)}"
        )
        new_user: dict[str, Any] = {
            "username": candidate,
            "email": normalized_email,
            "full_name": full_name or base,
            "profile_picture_url": picture_url,
            "profile_picture_filename": None,
            "hashed_password": "",
            "auth_provider": "google",
            "google_id": google_sub,
            "email_verified": True,
            "legacy_unverified": False,
            "pending_email": None,
            "token_version": 0,
            "is_active": True,
            "role": "Team Member",
            "department": "Engineering",
            "created_at": now_iso,
        }
        try:
            result = await db.users.insert_one(new_user)
            new_user["_id"] = result.inserted_id
            return new_user
        except DuplicateKeyError:
            concurrent_user = await db.users.find_one({"google_id": google_sub})
            if concurrent_user is not None:
                return await _resolve_existing_google_account(
                    db,
                    candidate_user=concurrent_user,
                    google_sub=google_sub,
                    normalized_email=normalized_email,
                    full_name=full_name,
                    picture_url=picture_url,
                )
            email_owner = await db.users.find_one(
                {"$or": [{"email": normalized_email}, {"pending_email": normalized_email}]}
            )
            if email_owner is not None:
                if (
                    str(email_owner.get("email", "")).strip().lower() != normalized_email
                    and email_owner.get("google_id") != google_sub
                ):
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="An account with this email already exists.",
                    )
                return await _resolve_existing_google_account(
                    db,
                    candidate_user=email_owner,
                    google_sub=google_sub,
                    normalized_email=normalized_email,
                    full_name=full_name,
                    picture_url=picture_url,
                )

    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not allocate a unique username for Google account.",
    )


async def process_google_callback(
    db: DatabaseManager,
    settings: Settings,
    *,
    code: Optional[str],
    state: Optional[str],
    error: Optional[str],
    error_description: Optional[str],
    tx_token: Optional[str] = None,
    http_client: Optional[httpx.AsyncClient] = None,
    id_token_verifier: Optional[GoogleIdTokenVerifier] = None,
) -> tuple[str, bool]:
    """Process Google OAuth callback and return (frontend redirect URL, should_clear_tx_cookie)."""
    login_error_base = f"{settings.frontend_url}/login"

    if error:
        msg = error_description or error or "Google authentication was cancelled or failed."
        return f"{login_error_base}?{urlencode({'error': msg})}", False

    if not settings.is_google_oauth_configured:
        return f"{login_error_base}?{urlencode({'error': 'Google OAuth is not configured.'})}", False

    if not code or not state:
        return f"{login_error_base}?{urlencode({'error': 'Missing OAuth code or state.'})}", False

    state_doc = await _consume_auth_token(db, raw_token=state, purposes=["google_oauth_state"])
    if state_doc is None:
        return f"{login_error_base}?{urlencode({'error': 'Invalid or expired OAuth state.'})}", False

    metadata = state_doc.get("metadata") or {}
    expected_tx_hash = metadata.get("tx_hash")
    if expected_tx_hash and (
        not tx_token or not secrets.compare_digest(hash_token(tx_token), str(expected_tx_hash))
    ):
        return (
            f"{login_error_base}?{urlencode({'error': 'Google sign-in session could not be verified for this browser.'})}",
            False,
        )

    code_verifier = metadata.get("code_verifier")
    expected_nonce_hash = metadata.get("nonce_hash")

    assert settings.google_client_id and settings.google_client_secret and settings.google_redirect_uri
    verifier = id_token_verifier or default_google_id_token_verifier

    try:
        owns_client = http_client is None
        client = http_client or httpx.AsyncClient(timeout=10.0)
        try:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_client_id,
                    "client_secret": settings.google_client_secret,
                    "redirect_uri": settings.google_redirect_uri,
                    "code_verifier": code_verifier,
                    "grant_type": "authorization_code",
                },
            )
            token_data = token_resp.json()
        finally:
            if owns_client:
                await client.aclose()

        if token_resp.status_code != 200 or "id_token" not in token_data:
            err_msg = token_data.get(
                "error_description", token_data.get("error", "Failed to exchange code with Google.")
            )
            return f"{login_error_base}?{urlencode({'error': str(err_msg)})}", True

        raw_id_token = token_data["id_token"]
        claims = await anyio.to_thread.run_sync(verifier, raw_id_token, settings.google_client_id)

        token_nonce = claims.get("nonce")
        if (
            not token_nonce
            or not expected_nonce_hash
            or not secrets.compare_digest(hash_token(str(token_nonce)), str(expected_nonce_hash))
        ):
            return (
                f"{login_error_base}?{urlencode({'error': 'Google ID token nonce validation failed.'})}",
                True,
            )

        google_sub = claims.get("sub")
        email = claims.get("email")
        if not google_sub or not email:
            return (
                f"{login_error_base}?{urlencode({'error': 'Google profile missing subject or email.'})}",
                True,
            )

        user = await _find_or_create_google_user(
            db,
            google_sub=str(google_sub),
            email=str(email),
            email_verified=bool(claims.get("email_verified")),
            full_name=claims.get("name") or claims.get("given_name"),
            picture_url=claims.get("picture"),
        )
        handoff_metadata = {"tx_hash": expected_tx_hash} if expected_tx_hash else None
        handoff_code = await _create_auth_token(
            db,
            purpose="google_handoff",
            user_id=str(user["_id"]),
            expires_delta=timedelta(seconds=settings.oauth_handoff_expire_seconds),
            metadata=handoff_metadata,
        )
        callback_base = _resolve_google_callback_url(settings)
        return f"{callback_base}?{urlencode({'code': handoff_code})}", False

    except HTTPException as exc:
        return f"{login_error_base}?{urlencode({'error': str(exc.detail)})}", True
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        logger.error("Google OAuth network failure: %s", type(exc).__name__)
        return (
            f"{login_error_base}?{urlencode({'error': 'Google authentication service timed out.'})}",
            True,
        )
    except Exception as exc:
        logger.warning("Google OAuth verification failed: %s", type(exc).__name__)
        return f"{login_error_base}?{urlencode({'error': 'Google authentication failed.'})}", True


async def exchange_google_handoff(
    db: DatabaseManager,
    settings: Settings,
    *,
    code: str,
    tx_token: Optional[str] = None,
) -> Token:
    now = utcnow()
    existing = await db.auth_tokens.find_one(
        {
            "token_hash": hash_token(code),
            "purpose": "google_handoff",
            "used_at": None,
            "expires_at": {"$gt": now},
        }
    )
    if existing is None or not existing.get("user_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired Google handoff code.",
        )

    expected_tx_hash = (existing.get("metadata") or {}).get("tx_hash")
    if expected_tx_hash and (
        not tx_token or not secrets.compare_digest(hash_token(tx_token), str(expected_tx_hash))
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Google sign-in must be completed from the browser session that started it.",
        )

    token_doc = await _consume_auth_token(db, raw_token=code, purposes=["google_handoff"])
    if token_doc is None or not token_doc.get("user_id"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired Google handoff code.",
        )

    user = await db.users.find_one({"_id": ObjectId(token_doc["user_id"])})
    if user is None or not user.get("is_active", True):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account is unavailable.")
    return await _issue_session_tokens(db, settings, user)


async def authenticate_google_mobile(
    db: DatabaseManager,
    settings: Settings,
    *,
    raw_id_token: str,
    id_token_verifier: Optional[GoogleIdTokenVerifier] = None,
) -> Token:
    allowed_audiences: list[str] = []
    if settings.google_client_id and settings.is_google_oauth_configured:
        allowed_audiences.append(settings.google_client_id)
    allowed_audiences.extend(settings.google_mobile_client_ids)
    allowed_audiences = [aud for aud in allowed_audiences if aud]
    if not allowed_audiences:
        raise ServiceUnavailableError("Google mobile authentication is not configured.")

    verifier = id_token_verifier or default_google_id_token_verifier
    try:
        claims = await anyio.to_thread.run_sync(verifier, raw_id_token, allowed_audiences)
    except Exception as exc:
        logger.warning("Google mobile ID token verification failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token.",
        ) from exc

    google_sub = claims.get("sub")
    email = claims.get("email")
    if not google_sub or not email:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google token missing subject or email.",
        )

    user = await _find_or_create_google_user(
        db,
        google_sub=str(google_sub),
        email=str(email),
        email_verified=bool(claims.get("email_verified")),
        full_name=claims.get("name") or claims.get("given_name"),
        picture_url=claims.get("picture"),
    )
    return await _issue_session_tokens(db, settings, user)


async def link_google_account(
    db: DatabaseManager,
    settings: Settings,
    *,
    current_user: dict[str, Any],
    raw_id_token: str,
    id_token_verifier: Optional[GoogleIdTokenVerifier] = None,
) -> dict[str, Any]:
    allowed_audiences: list[str] = []
    if settings.google_client_id and settings.is_google_oauth_configured:
        allowed_audiences.append(settings.google_client_id)
    allowed_audiences.extend(settings.google_mobile_client_ids)
    allowed_audiences = [aud for aud in allowed_audiences if aud]
    if not allowed_audiences:
        raise ServiceUnavailableError("Google authentication is not configured.")

    verifier = id_token_verifier or default_google_id_token_verifier
    try:
        claims = await anyio.to_thread.run_sync(verifier, raw_id_token, allowed_audiences)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Google ID token.",
        ) from exc

    if not claims.get("email_verified") or not claims.get("sub") or not claims.get("email"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account must have a verified email.",
        )

    google_sub = str(claims["sub"])
    google_email = str(claims["email"]).strip().lower()
    if google_email != str(current_user["email"]).strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Google account email must match your account email.",
        )

    existing_other = await db.users.find_one(
        {"google_id": google_sub, "_id": {"$ne": current_user["_id"]}}
    )
    if existing_other is not None:
        raise ConflictError("This Google account is already linked to another user.")

    updates: dict[str, Any] = {
        "google_id": google_sub,
        "email_verified": True,
        "legacy_unverified": False,
        "auth_provider": "local+google"
        if current_user.get("auth_provider") == "local"
        else current_user.get("auth_provider", "local+google"),
    }
    if not current_user.get("profile_picture_url") and claims.get("picture"):
        updates["profile_picture_url"] = claims["picture"]

    updated = await db.users.find_one_and_update(
        {"_id": current_user["_id"]},
        {"$set": updates},
        return_document=ReturnDocument.AFTER,
    )
    assert updated is not None
    return user_to_response(updated)
