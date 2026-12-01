from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.exceptions import ConflictError, ServiceUnavailableError
from core.rate_limit import rate_limit
from core.security import (
    get_app_settings,
    get_current_user,
    hash_password_async,
    utcnow,
    validate_password_policy,
    verify_password_async,
)
from routers.dependencies import get_email_service, get_storage_service, get_ws_manager
from schemas.user import UserResponse, UserUpdate
from services.auth_service import _create_auth_token, user_to_response
from services.email_service import EmailService
from services.storage_service import ProfileStorageService
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["users"])


@router.get("/users/me", response_model=UserResponse, summary="Get authenticated user profile")
async def read_users_me(current_user: dict = Depends(get_current_user)) -> dict[str, Any]:
    return user_to_response(current_user)


@router.put(
    "/users/update",
    response_model=UserResponse,
    summary="Update authenticated user profile, password, or initiate verified email change",
)
async def update_user(
    update_data: UserUpdate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailService = Depends(get_email_service),
    storage_service: ProfileStorageService = Depends(get_storage_service),
    settings: Settings = Depends(get_app_settings),
    ws_manager: ConnectionManager = Depends(get_ws_manager),
) -> dict[str, Any]:
    fields_set = update_data.model_fields_set
    user_id = current_user["_id"]
    user_id_str = current_user["_id_str"]

    if "username" in fields_set and update_data.username is not None:
        if update_data.username.strip() != current_user["username"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Username is immutable and cannot be changed.",
            )

    db_user = await db.users.find_one({"_id": user_id})
    if db_user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    update_fields: dict[str, Any] = {}
    pending_email_to_send: str | None = None
    password_changed = False
    old_managed_filename_to_delete: str | None = None

    # Validate password change first before touching any fields
    if "password" in fields_set and update_data.password is not None:
        stored_hash = db_user.get("hashed_password")
        if not stored_hash and db_user.get("google_id"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Password cannot be changed for Google-only accounts.",
            )
        if not update_data.old_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is required to set a new password.",
            )
        is_valid, _ = await verify_password_async(update_data.old_password, stored_hash)
        if not is_valid:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incorrect current password.",
            )
        try:
            validate_password_policy(
                update_data.password,
                username=db_user.get("username"),
                email=db_user.get("email"),
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc)
            ) from exc

        update_fields["hashed_password"] = await hash_password_async(update_data.password)
        password_changed = True

    # Validate email change (preserving compatibility when client resends current unchanged email)
    if "email" in fields_set and update_data.email is not None:
        new_email = str(update_data.email).strip().lower()
        current_email = str(db_user["email"]).strip().lower()
        if new_email == current_email and db_user.get("pending_email"):
            update_fields["pending_email"] = None
        elif new_email != current_email:
            stored_hash = db_user.get("hashed_password")
            if stored_hash:
                if not update_data.old_password:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Current password is required to change your email address.",
                    )
                is_valid, _ = await verify_password_async(update_data.old_password, stored_hash)
                if not is_valid:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Incorrect current password.",
                    )
            if not email_service.is_configured:
                raise ServiceUnavailableError(
                    "Email change requires verification, but email delivery is currently disabled."
                )
            conflict = await db.users.find_one(
                {
                    "_id": {"$ne": user_id},
                    "$or": [{"email": new_email}, {"pending_email": new_email}],
                }
            )
            if conflict is not None:
                raise ConflictError("Email address is already in use.")

            update_fields["pending_email"] = new_email
            pending_email_to_send = new_email

    # Descriptive profile fields (distinguishing omitted vs explicit None/empty)
    if "full_name" in fields_set:
        update_fields["full_name"] = update_data.full_name
    if "role" in fields_set:
        update_fields["role"] = update_data.role
    if "department" in fields_set:
        update_fields["department"] = update_data.department

    # Profile picture URL validation
    if "profile_picture_url" in fields_set:
        if update_data.profile_picture_url is None:
            old_managed_filename_to_delete = db_user.get("profile_picture_filename")
            update_fields["profile_picture_url"] = None
            update_fields["profile_picture_filename"] = None
        elif update_data.profile_picture_url != db_user.get("profile_picture_url"):
            managed_name = storage_service.extract_managed_filename(update_data.profile_picture_url)
            if not managed_name or managed_name != db_user.get("profile_picture_filename"):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Profile picture URL must refer to your uploaded managed image.",
                )
            update_fields["profile_picture_url"] = f"{settings.public_base_url}/uploads/{managed_name}"

    updated_user = db_user
    if update_fields or password_changed:
        now = utcnow()
        update_ops: dict[str, Any] = {}
        if update_fields:
            update_ops["$set"] = update_fields
        if password_changed:
            update_ops["$inc"] = {"token_version": 1}

        async def _apply_update(session: Any) -> dict[str, Any] | None:
            doc = await db.users.find_one_and_update(
                {"_id": user_id},
                update_ops,
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if password_changed:
                await db.sessions.update_many(
                    {"user_id": user_id_str, "revoked_at": None},
                    {"$set": {"revoked_at": now, "revoked_reason": "password_changed"}},
                    session=session,
                )
            return doc

        try:
            res_doc = await db.run_in_transaction(_apply_update)
        except DuplicateKeyError as exc:
            raise ConflictError("Email address is already in use.") from exc

        if res_doc is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
        updated_user = res_doc

        if pending_email_to_send is not None:
            try:
                raw_token = await _create_auth_token(
                    db,
                    purpose="email_change",
                    user_id=user_id_str,
                    expires_delta=timedelta(hours=settings.email_verification_token_expire_hours),
                    metadata={"target_email": pending_email_to_send},
                    invalidate_prior_for_user=True,
                )
                verify_link = f"{settings.frontend_url}/verify-email?token={raw_token}"
                await email_service.send_verification_email(
                    to_email=pending_email_to_send,
                    username=db_user["username"],
                    verify_link=verify_link,
                    expires_hours=settings.email_verification_token_expire_hours,
                )
            except Exception:
                await db.users.update_one(
                    {"_id": user_id},
                    {"$set": {"pending_email": db_user.get("pending_email")}},
                )
                raise

        if password_changed:
            await ws_manager.close_user_connections(
                db_user["username"], code=4001, reason="Password changed"
            )

    if old_managed_filename_to_delete:
        await storage_service.delete_managed_file(old_managed_filename_to_delete)

    return user_to_response(updated_user)


@router.post(
    "/users/profile-picture",
    dependencies=[Depends(rate_limit("upload_avatar", max_requests=20, window_seconds=300))],
    summary="Upload and validate a profile picture (JPEG, PNG, or WEBP)",
)
async def upload_profile_picture(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    storage_service: ProfileStorageService = Depends(get_storage_service),
) -> dict[str, str]:
    old_filename = current_user.get("profile_picture_filename")
    if not old_filename and current_user.get("profile_picture_url"):
        old_filename = storage_service.extract_managed_filename(current_user.get("profile_picture_url"))

    new_filename, file_url = await storage_service.save_profile_picture(file)

    try:
        updated = await db.users.find_one_and_update(
            {"_id": current_user["_id"]},
            {
                "$set": {
                    "profile_picture_url": file_url,
                    "profile_picture_filename": new_filename,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
        if updated is None:
            await storage_service.delete_managed_file(new_filename)
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    except HTTPException:
        await storage_service.delete_managed_file(new_filename)
        raise
    except Exception:
        await storage_service.delete_managed_file(new_filename)
        raise

    if old_filename and old_filename != new_filename:
        await storage_service.delete_managed_file(old_filename)

    return {"profile_picture_url": file_url}


@router.get(
    "/uploads/{filename}",
    summary="Serve a stored profile picture with safe content-type headers",
)
async def serve_profile_picture(
    filename: str,
    storage_service: ProfileStorageService = Depends(get_storage_service),
) -> FileResponse:
    resolved = storage_service.resolve_upload_path(filename)
    if not resolved.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")
    return FileResponse(
        path=resolved,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'",
            "Cache-Control": "public, max-age=86400",
        },
    )
