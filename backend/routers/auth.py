from __future__ import annotations

from typing import Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.rate_limit import rate_limit
from core.security import get_app_settings, get_current_user
from routers.dependencies import (
    get_email_service,
    get_google_http_client,
    get_google_id_token_verifier,
    get_ws_manager,
)
from schemas.auth import (
    ForgotPasswordRequest,
    GoogleAuthStatusResponse,
    GoogleHandoffExchangeRequest,
    GoogleLinkRequest,
    GoogleMobileAuthRequest,
    LogoutRequest,
    RefreshTokenRequest,
    ResendVerificationRequest,
    ResetPasswordRequest,
    Token,
    UserCreate,
    VerifyEmailRequest,
)
from schemas.user import UserResponse
from services import auth_service
from services.auth_service import GoogleIdTokenVerifier
from services.email_service import EmailService
from services.websocket_manager import ConnectionManager

router = APIRouter(tags=["auth"])

REFRESH_COOKIE_NAME = "plannex_refresh_token"


def _set_refresh_cookie(response: Response, refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.app_env == "production",
        samesite="lax",
        max_age=settings.refresh_token_expire_days * 86400,
        path="/auth",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/auth",
        secure=settings.app_env == "production",
        samesite="lax",
    )


def _validate_cookie_origin(request: Request, settings: Settings) -> None:
    origin = request.headers.get("origin")
    if origin and origin not in settings.cors_allowed_origins:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Origin not allowed for cookie-based authentication.",
        )


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("register", max_requests=10, window_seconds=300))],
    summary="Register a new local account",
)
async def register(
    user: UserCreate,
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailService = Depends(get_email_service),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    return await auth_service.register_user(db, email_service, settings, user)


@router.post(
    "/login",
    response_model=Token,
    dependencies=[Depends(rate_limit("login", max_requests=15, window_seconds=300))],
    summary="Authenticate with username and password",
)
async def login(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> Token:
    token = await auth_service.authenticate_with_password(
        db, settings, username=form_data.username, password=form_data.password
    )
    if token.refresh_token:
        _set_refresh_cookie(response, token.refresh_token, settings)
    return token


@router.post(
    "/auth/refresh",
    response_model=Token,
    dependencies=[Depends(rate_limit("refresh", max_requests=30, window_seconds=300))],
    summary="Rotate refresh token and issue a new access token",
)
async def refresh_token(
    request: Request,
    response: Response,
    payload: Optional[RefreshTokenRequest] = None,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    ws_manager: ConnectionManager = Depends(get_ws_manager),
) -> Token:
    raw_refresh = payload.refresh_token if payload and payload.refresh_token else None
    if not raw_refresh:
        cookie_token = request.cookies.get(REFRESH_COOKIE_NAME)
        if cookie_token:
            _validate_cookie_origin(request, settings)
            raw_refresh = cookie_token

    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = await auth_service.refresh_session_tokens(
        db, settings, ws_manager, raw_refresh_token=raw_refresh
    )
    if token.refresh_token:
        _set_refresh_cookie(response, token.refresh_token, settings)
    return token


@router.post("/auth/logout", summary="Revoke the active session (or all user sessions)")
async def logout(
    response: Response,
    payload: Optional[LogoutRequest] = None,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    ws_manager: ConnectionManager = Depends(get_ws_manager),
) -> dict[str, str]:
    await auth_service.revoke_sessions(
        db,
        ws_manager,
        user_id=current_user["_id_str"],
        username=current_user["username"],
        session_id=current_user.get("_session_id"),
        refresh_token=payload.refresh_token if payload else None,
        revoke_all=bool(payload and payload.revoke_all),
    )
    _clear_refresh_cookie(response, settings)
    return {"message": "Logged out successfully"}


@router.post(
    "/auth/verify-email",
    dependencies=[Depends(rate_limit("verify_email", max_requests=20, window_seconds=300))],
    summary="Verify email ownership using a single-use verification token",
)
async def verify_email_post(
    payload: VerifyEmailRequest,
    db: DatabaseManager = Depends(get_db_manager),
) -> dict:
    updated_user = await auth_service.verify_email(db, raw_token=payload.token)
    return {
        "message": "Email verified successfully",
        "email": updated_user["email"],
        "email_verified": True,
    }


@router.get(
    "/auth/verify-email",
    dependencies=[Depends(rate_limit("verify_email", max_requests=20, window_seconds=300))],
    summary="Verify email ownership via verification link query parameter",
)
async def verify_email_get(
    token: str = Query(..., min_length=16, max_length=256),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict:
    updated_user = await auth_service.verify_email(db, raw_token=token.strip())
    return {
        "message": "Email verified successfully",
        "email": updated_user["email"],
        "email_verified": True,
    }


@router.post(
    "/auth/resend-verification",
    dependencies=[Depends(rate_limit("resend_verification", max_requests=5, window_seconds=300))],
    summary="Resend email verification link",
)
async def resend_verification(
    payload: ResendVerificationRequest,
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailService = Depends(get_email_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, str]:
    await auth_service.resend_verification(db, email_service, settings, email=payload.email)
    return {"message": "If your email requires verification, a verification link has been sent."}


@router.post(
    "/forgot-password",
    dependencies=[Depends(rate_limit("forgot_password", max_requests=5, window_seconds=300))],
    summary="Request a single-use password reset email",
)
async def forgot_password(
    req: ForgotPasswordRequest,
    db: DatabaseManager = Depends(get_db_manager),
    email_service: EmailService = Depends(get_email_service),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, str]:
    await auth_service.request_password_reset(db, email_service, settings, email=req.email)
    return {"message": "If that email is registered, a password reset link has been sent."}


@router.post(
    "/reset-password",
    dependencies=[Depends(rate_limit("reset_password", max_requests=10, window_seconds=300))],
    summary="Reset password with a single-use reset token",
)
async def reset_password(
    req: ResetPasswordRequest,
    db: DatabaseManager = Depends(get_db_manager),
    ws_manager: ConnectionManager = Depends(get_ws_manager),
) -> dict[str, str]:
    await auth_service.reset_password(db, ws_manager, raw_token=req.token, new_password=req.new_password)
    return {"message": "Password reset successfully"}


@router.get(
    "/auth/google/status",
    response_model=GoogleAuthStatusResponse,
    summary="Check whether Google OAuth is configured on the backend",
)
async def google_auth_status(
    settings: Settings = Depends(get_app_settings),
) -> GoogleAuthStatusResponse:
    configured = settings.is_google_oauth_configured
    return GoogleAuthStatusResponse(
        configured=configured,
        client_id=settings.google_client_id if configured else None,
    )


@router.get("/auth/google/login", summary="Initiate Google OAuth 2.0 / OIDC login with PKCE and state")
async def google_login(
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    auth_url = await auth_service.create_google_authorization_url(db, settings)
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/auth/google/callback", summary="Handle Google OAuth callback and issue single-use handoff code"
)
async def google_callback(
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    http_client: Optional[httpx.AsyncClient] = Depends(get_google_http_client),
    id_token_verifier: GoogleIdTokenVerifier = Depends(get_google_id_token_verifier),
) -> RedirectResponse:
    redirect_url = await auth_service.process_google_callback(
        db,
        settings,
        code=code,
        state=state,
        error=error,
        error_description=error_description,
        http_client=http_client,
        id_token_verifier=id_token_verifier,
    )
    return RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)


@router.post(
    "/auth/google/exchange",
    response_model=Token,
    dependencies=[Depends(rate_limit("google_exchange", max_requests=20, window_seconds=300))],
    summary="Exchange single-use Google OAuth handoff code for session tokens",
)
async def google_exchange(
    response: Response,
    payload: GoogleHandoffExchangeRequest,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> Token:
    token = await auth_service.exchange_google_handoff(db, settings, code=payload.code)
    if token.refresh_token:
        _set_refresh_cookie(response, token.refresh_token, settings)
    return token


@router.post(
    "/auth/google/mobile",
    response_model=Token,
    dependencies=[Depends(rate_limit("google_mobile", max_requests=20, window_seconds=300))],
    summary="Authenticate native mobile client using a verified Google ID token",
)
async def google_mobile_auth(
    payload: GoogleMobileAuthRequest,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    id_token_verifier: GoogleIdTokenVerifier = Depends(get_google_id_token_verifier),
) -> Token:
    return await auth_service.authenticate_google_mobile(
        db, settings, raw_id_token=payload.id_token, id_token_verifier=id_token_verifier
    )


@router.post(
    "/auth/google/link",
    response_model=UserResponse,
    dependencies=[Depends(rate_limit("google_link", max_requests=10, window_seconds=300))],
    summary="Link a verified Google account to the currently authenticated user",
)
async def google_link_account(
    payload: GoogleLinkRequest,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    id_token_verifier: GoogleIdTokenVerifier = Depends(get_google_id_token_verifier),
) -> dict:
    return await auth_service.link_google_account(
        db,
        settings,
        current_user=current_user,
        raw_id_token=payload.id_token,
        id_token_verifier=id_token_verifier,
    )
