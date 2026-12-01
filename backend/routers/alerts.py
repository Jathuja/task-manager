from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, Response, status

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.rate_limit import rate_limit
from core.security import get_app_settings, get_current_user
from schemas.alert import AlertResponse, WsTicketResponse
from services.alert_service import (
    clear_user_alerts,
    dismiss_alert,
    list_user_alerts,
    mark_alert_read,
)
from services.auth_service import _create_auth_token

router = APIRouter(prefix="/api/v1/alerts", tags=["alerts"])


@router.get(
    "",
    response_model=list[AlertResponse],
    summary="List persistent user notifications and deadline alerts",
)
async def get_alerts(
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> list[dict[str, Any]]:
    return await list_user_alerts(db, settings, current_user["username"])


@router.post(
    "/ws-ticket",
    response_model=WsTicketResponse,
    dependencies=[Depends(rate_limit("ws_ticket", max_requests=30, window_seconds=60))],
    summary="Issue a short-lived single-use WebSocket authentication ticket",
)
async def create_ws_ticket(
    response: Response,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> WsTicketResponse:
    response.headers["Cache-Control"] = "no-store, no-cache, max-age=0, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    ticket = await _create_auth_token(
        db,
        purpose="ws_ticket",
        user_id=current_user["_id_str"],
        expires_delta=timedelta(seconds=settings.ws_ticket_expire_seconds),
        metadata={
            "username": current_user["username"],
            "session_id": current_user["_session_id"],
        },
    )
    return WsTicketResponse(ticket=ticket, expires_in=settings.ws_ticket_expire_seconds)


@router.put("/{alert_id}/read", summary="Mark a specific notification or alert as read")
async def mark_read(
    alert_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    updated = await mark_alert_read(db, current_user["username"], alert_id)
    return {"message": "Marked as read", "id": updated["id"]}


@router.delete("/clear", summary="Clear or dismiss all alerts for the authenticated user")
async def clear_alerts(
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, str]:
    await clear_user_alerts(db, current_user["username"])
    return {"message": "Alerts cleared"}


@router.delete(
    "/{alert_id}",
    status_code=status.HTTP_200_OK,
    summary="Dismiss or delete a single notification",
)
async def delete_alert(
    alert_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, str]:
    await dismiss_alert(db, current_user["username"], alert_id)
    return {"message": "Alert dismissed"}
