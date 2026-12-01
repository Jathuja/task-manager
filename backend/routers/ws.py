from __future__ import annotations

import asyncio
import logging
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect, status

from core.config import Settings, get_settings
from core.database import DatabaseManager
from core.security import authenticate_access_token, utcnow
from services.auth_service import _consume_auth_token
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)

router = APIRouter(tags=["websockets"])


async def _is_ws_session_valid(db: DatabaseManager, auth_ctx: dict) -> bool:
    session = await db.sessions.find_one(
        {
            "session_id": auth_ctx["session_id"],
            "user_id": auth_ctx["user_id"],
            "revoked_at": None,
            "expires_at": {"$gt": utcnow()},
        }
    )
    if session is None:
        return False

    user = await db.users.find_one({"_id": ObjectId(auth_ctx["user_id"])})
    if user is None or not user.get("is_active", True):
        return False
    return int(user.get("token_version", 0)) == int(auth_ctx.get("token_version", 0))


async def _authenticate_ws_connection(
    websocket: WebSocket,
    user_id: str,
    db: DatabaseManager,
    settings: Settings,
) -> Optional[dict]:
    # Never accept long-lived JWTs in query strings
    if websocket.query_params.get("token"):
        logger.warning("Rejected WebSocket connection attempting query-string token auth.")
        return None

    origin = websocket.headers.get("origin")
    if origin and origin not in settings.cors_allowed_origins:
        logger.warning("Rejected WebSocket connection from disallowed origin=%s", origin)
        return None

    ticket = websocket.query_params.get("ticket")
    if ticket:
        ticket_doc = await _consume_auth_token(db, raw_token=ticket, purposes=["ws_ticket"])
        if ticket_doc is None or not ticket_doc.get("user_id"):
            return None
        meta = ticket_doc.get("metadata") or {}
        if meta.get("username") != user_id:
            logger.warning("Rejected WebSocket impersonation attempt target=%s", user_id)
            return None

        session_id = meta.get("session_id")
        now = utcnow()
        session = await db.sessions.find_one(
            {
                "session_id": session_id,
                "user_id": ticket_doc["user_id"],
                "revoked_at": None,
                "expires_at": {"$gt": now},
            }
        )
        if session is None:
            return None

        user = await db.users.find_one({"_id": ObjectId(ticket_doc["user_id"])})
        if user is None or not user.get("is_active", True) or user.get("username") != user_id:
            return None
        return {
            "username": user["username"],
            "user_id": str(user["_id"]),
            "session_id": session_id,
            "token_version": int(user.get("token_version", 0)),
        }

    auth_header = websocket.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        bearer_token = auth_header[7:].strip()
        try:
            user = await authenticate_access_token(bearer_token, db=db, settings=settings)
        except HTTPException:
            return None
        if user.get("username") != user_id:
            logger.warning("Rejected WebSocket impersonation attempt target=%s", user_id)
            return None
        return {
            "username": user["username"],
            "user_id": user["_id_str"],
            "session_id": user["_session_id"],
            "token_version": int(user.get("token_version", 0)),
        }

    return None


@router.websocket("/ws/notifications/{user_id}")
async def websocket_notifications(websocket: WebSocket, user_id: str) -> None:
    db: DatabaseManager = websocket.app.state.db_manager
    settings: Settings = getattr(websocket.app.state, "settings", None) or get_settings()
    ws_manager: ConnectionManager = websocket.app.state.ws_manager

    auth_ctx = await _authenticate_ws_connection(websocket, user_id, db, settings)
    if auth_ctx is None:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    accepted = await ws_manager.connect(websocket, user_id)
    if not accepted:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return

    loop = asyncio.get_running_loop()
    last_session_check = loop.time()
    wait_timeout = min(settings.ws_idle_timeout_seconds, settings.ws_session_recheck_seconds)

    try:
        while True:
            try:
                data = await asyncio.wait_for(
                    websocket.receive_text(),
                    timeout=wait_timeout,
                )
            except asyncio.TimeoutError:
                if not await _is_ws_session_valid(db, auth_ctx):
                    await websocket.close(code=4001, reason="Session expired or revoked")
                    break
                last_session_check = loop.time()
                continue

            now_mono = loop.time()
            if now_mono - last_session_check >= settings.ws_session_recheck_seconds:
                if not await _is_ws_session_valid(db, auth_ctx):
                    await websocket.close(code=4001, reason="Session expired or revoked")
                    break
                last_session_check = now_mono

            if len(data.encode("utf-8")) > settings.ws_max_message_bytes:
                await websocket.close(code=status.WS_1009_MESSAGE_TOO_BIG)
                break

            if data.strip().lower() == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.warning("WebSocket loop error for user=%s: %s", user_id, type(exc).__name__)
    finally:
        ws_manager.disconnect(websocket, user_id)
