from __future__ import annotations

import logging
from typing import Dict, List

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class ConnectionManager:
    """In-memory WebSocket connection manager scoped per authenticated user.

    Note: Connections are stored in process memory; horizontal multi-worker
    deployments require a shared pub/sub broker for cross-worker fanout.
    """

    def __init__(self, max_connections_per_user: int = 5) -> None:
        self.active_connections: Dict[str, List[WebSocket]] = {}
        self.max_connections_per_user = max_connections_per_user

    def can_connect(self, user_id: str) -> bool:
        return len(self.active_connections.get(user_id, [])) < self.max_connections_per_user

    async def connect(self, websocket: WebSocket, user_id: str) -> bool:
        if not self.can_connect(user_id):
            return False
        await websocket.accept()
        self.active_connections.setdefault(user_id, []).append(websocket)
        return True

    def disconnect(self, websocket: WebSocket, user_id: str) -> None:
        conns = self.active_connections.get(user_id)
        if not conns:
            return
        try:
            conns.remove(websocket)
        except ValueError:
            pass
        if not conns:
            self.active_connections.pop(user_id, None)

    async def send_personal_message(self, message: str, user_id: str) -> None:
        conns = list(self.active_connections.get(user_id, []))
        if not conns:
            return
        for connection in conns:
            try:
                await connection.send_text(message)
            except Exception as exc:
                logger.warning(
                    "WebSocket send failed for user=%s (%s); cleaning up socket.",
                    user_id,
                    type(exc).__name__,
                )
                self.disconnect(connection, user_id)

    async def close_user_connections(
        self, user_id: str, code: int = 4001, reason: str = "Session revoked"
    ) -> None:
        conns = list(self.active_connections.get(user_id, []))
        for connection in conns:
            try:
                await connection.close(code=code, reason=reason)
            except Exception:
                pass
            finally:
                self.disconnect(connection, user_id)

    async def close_all(self) -> None:
        for user_id in list(self.active_connections.keys()):
            await self.close_user_connections(user_id, code=1001, reason="Server shutting down")


manager = ConnectionManager()
