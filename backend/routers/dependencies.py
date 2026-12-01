from __future__ import annotations

from typing import Optional

import httpx
from fastapi import Depends, Request

from core.config import Settings
from core.security import get_app_settings
from services.auth_service import GoogleIdTokenVerifier, default_google_id_token_verifier
from services.email_service import EmailService, SmtpEmailService
from services.storage_service import ProfileStorageService
from services.websocket_manager import ConnectionManager


def get_email_service(request: Request, settings: Settings = Depends(get_app_settings)) -> EmailService:
    svc = getattr(request.app.state, "email_service", None)
    if svc is not None:
        return svc
    return SmtpEmailService(settings)


def get_storage_service(
    request: Request, settings: Settings = Depends(get_app_settings)
) -> ProfileStorageService:
    svc = getattr(request.app.state, "storage_service", None)
    if svc is not None:
        return svc
    return ProfileStorageService(settings)


def get_ws_manager(request: Request) -> ConnectionManager:
    return request.app.state.ws_manager


def get_google_http_client(request: Request) -> Optional[httpx.AsyncClient]:
    return getattr(request.app.state, "google_http_client", None)


def get_google_id_token_verifier(request: Request) -> GoogleIdTokenVerifier:
    verifier = getattr(request.app.state, "google_id_token_verifier", None)
    return verifier if verifier is not None else default_google_id_token_verifier
