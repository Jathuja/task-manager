from __future__ import annotations

from typing import Optional
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import OAuth2PasswordRequestForm

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.rate_limit import rate_limit
from core.security import generate_opaque_token, get_app_settings, get_current_user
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
OAUTH_TX_COOKIE_NAME = "plannex_oauth_tx"


def _set_no_store_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store, no-cache, max-age=0, must-revalidate"
    response.headers["Pragma"] = "no-cache"


def _set_refresh_cookie(response: Response, refresh_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh_token,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite=settings.cookie_samesite,
        max_age=settings.refresh_token_expire_days * 86400,
        path="/auth",
    )


def _clear_refresh_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path="/auth",
        secure=settings.effective_cookie_secure,
        samesite=settings.cookie_samesite,
    )


def _oauth_tx_samesite(settings: Settings) -> str:
    return "none" if settings.cookie_samesite == "none" else "lax"


def _set_oauth_tx_cookie(response: Response, tx_token: str, settings: Settings) -> None:
    response.set_cookie(
        key=OAUTH_TX_COOKIE_NAME,
        value=tx_token,
        httponly=True,
        secure=settings.effective_cookie_secure,
        samesite=_oauth_tx_samesite(settings),
        max_age=settings.oauth_state_expire_seconds,
        path="/auth/google",
    )


def _clear_oauth_tx_cookie(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        key=OAUTH_TX_COOKIE_NAME,
        path="/auth/google",
        secure=settings.effective_cookie_secure,
        samesite=_oauth_tx_samesite(settings),
    )


def _should_omit_json_refresh_token(request: Request, *, used_cookie_auth: bool = False) -> bool:
    transport = request.headers.get("x-auth-transport", "").strip().lower()
    if transport == "cookie":
        return True
    if transport == "json":
        return False
    if used_cookie_auth or request.headers.get("origin"):
        return True
    return False


def _prepare_token_response(
    token: Token,
    request: Request,
    response: Response,
    settings: Settings,
    *,
    used_cookie_auth: bool = False,
    set_cookie: bool = True,
) -> Token:
    _set_no_store_headers(response)
    if set_cookie and token.refresh_token:
        _set_refresh_cookie(response, token.refresh_token, settings)
    if _should_omit_json_refresh_token(request, used_cookie_auth=used_cookie_auth):
        return token.model_copy(update={"refresh_token": None})
    return token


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
    response_model_exclude_none=True,
    dependencies=[Depends(rate_limit("login", max_requests=15, window_seconds=300))],
    summary="Authenticate with username and password",
)
async def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> Token:
    token = await auth_service.authenticate_with_password(
        db, settings, username=form_data.username, password=form_data.password
    )
    return _prepare_token_response(token, request, response, settings)


@router.post(
    "/auth/refresh",
    response_model=Token,
    response_model_exclude_none=True,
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
    used_cookie_auth = False
    raw_refresh = payload.refresh_token if payload and payload.refresh_token else None
    if not raw_refresh:
        cookie_token = request.cookies.get(REFRESH_COOKIE_NAME)
        if cookie_token:
            _validate_cookie_origin(request, settings)
            raw_refresh = cookie_token
            used_cookie_auth = True

    if not raw_refresh:
        _set_no_store_headers(response)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = await auth_service.refresh_session_tokens(
        db, settings, ws_manager, raw_refresh_token=raw_refresh
    )
    return _prepare_token_response(token, request, response, settings, used_cookie_auth=used_cookie_auth)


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
    _set_no_store_headers(response)
    _clear_refresh_cookie(response, settings)
    return {"message": "Logged out successfully"}


@router.post(
    "/auth/verify-email",
    dependencies=[Depends(rate_limit("verify_email", max_requests=20, window_seconds=300))],
    summary="Verify email ownership using a single-use verification token",
)
async def verify_email_post(
    response: Response,
    payload: VerifyEmailRequest,
    db: DatabaseManager = Depends(get_db_manager),
) -> dict:
    _set_no_store_headers(response)
    updated_user = await auth_service.verify_email(db, raw_token=payload.token)
    return {
        "message": "Email verified successfully",
        "email": updated_user["email"],
        "email_verified": True,
    }


@router.get(
    "/auth/verify-email",
    dependencies=[Depends(rate_limit("verify_email", max_requests=20, window_seconds=300))],
    summary="Redirect verification links to the interactive frontend confirmation page without consuming the token",
)
async def verify_email_get(
    token: str = Query(..., min_length=16, max_length=256),
    settings: Settings = Depends(get_app_settings),
) -> RedirectResponse:
    # Never consume single-use verification tokens on GET so link prefetchers/scanners cannot burn them.
    target = f"{settings.frontend_url}/verify-email?{urlencode({'token': token.strip()})}"
    redirect = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    _set_no_store_headers(redirect)
    return redirect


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
    oauth_tx = generate_opaque_token(32)
    auth_url = await auth_service.create_google_authorization_url(db, settings, tx_token=oauth_tx)
    redirect = RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)
    _set_no_store_headers(redirect)
    _set_oauth_tx_cookie(redirect, oauth_tx, settings)
    return redirect


@router.get(
    "/auth/google/callback", summary="Handle Google OAuth callback and issue single-use handoff code"
)
async def google_callback(
    request: Request,
    code: Optional[str] = None,
    state: Optional[str] = None,
    error: Optional[str] = None,
    error_description: Optional[str] = None,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    http_client: Optional[httpx.AsyncClient] = Depends(get_google_http_client),
    id_token_verifier: GoogleIdTokenVerifier = Depends(get_google_id_token_verifier),
) -> RedirectResponse:
    oauth_tx = request.cookies.get(OAUTH_TX_COOKIE_NAME)
    redirect_url, clear_tx_cookie = await auth_service.process_google_callback(
        db,
        settings,
        code=code,
        state=state,
        error=error,
        error_description=error_description,
        tx_token=oauth_tx,
        http_client=http_client,
        id_token_verifier=id_token_verifier,
    )
    redirect = RedirectResponse(url=redirect_url, status_code=status.HTTP_302_FOUND)
    _set_no_store_headers(redirect)
    if clear_tx_cookie:
        _clear_oauth_tx_cookie(redirect, settings)
    return redirect


@router.post(
    "/auth/google/exchange",
    response_model=Token,
    response_model_exclude_none=True,
    dependencies=[Depends(rate_limit("google_exchange", max_requests=20, window_seconds=300))],
    summary="Exchange single-use Google OAuth handoff code for session tokens",
)
async def google_exchange(
    request: Request,
    response: Response,
    payload: GoogleHandoffExchangeRequest,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> Token:
    _validate_cookie_origin(request, settings)
    oauth_tx = request.cookies.get(OAUTH_TX_COOKIE_NAME)
    token = await auth_service.exchange_google_handoff(
        db, settings, code=payload.code, tx_token=oauth_tx
    )
    _clear_oauth_tx_cookie(response, settings)
    return _prepare_token_response(token, request, response, settings)


@router.post(
    "/auth/google/mobile",
    response_model=Token,
    response_model_exclude_none=True,
    dependencies=[Depends(rate_limit("google_mobile", max_requests=20, window_seconds=300))],
    summary="Authenticate native mobile client using a verified Google ID token",
)
async def google_mobile_auth(
    response: Response,
    payload: GoogleMobileAuthRequest,
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    id_token_verifier: GoogleIdTokenVerifier = Depends(get_google_id_token_verifier),
) -> Token:
    _set_no_store_headers(response)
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
