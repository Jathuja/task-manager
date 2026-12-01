from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class ActivityResponse(BaseModel):
    id: str
    action: str
    description: str
    user_id: str
    project_id: Optional[str] = None
    created_at: str
