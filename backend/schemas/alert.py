from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class AlertResponse(BaseModel):
    id: str
    alert_id: str
    user_id: str
    title: str
    message: str
    type: str
    is_read: bool
    created_at: str
    task_id: Optional[int | str] = None


class WsTicketResponse(BaseModel):
    ticket: str
    expires_in: int
