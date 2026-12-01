from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo.errors import PyMongoError

from core.database import DatabaseManager

logger = logging.getLogger(__name__)


async def log_activity(
    db: DatabaseManager,
    *,
    action: str,
    description: str,
    user_id: str,
    project_id: Optional[str] = None,
) -> bool:
    """Persist an activity record without failing an already-committed domain mutation.

    Suppresses immediate identical duplicates within a 2-second window.
    """
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    try:
        recent_cutoff = (now - timedelta(seconds=2)).isoformat()
        duplicate = await db.activity_logs.find_one(
            {
                "user_id": user_id,
                "action": action,
                "description": description,
                "project_id": project_id,
                "created_at": {"$gte": recent_cutoff},
            }
        )
        if duplicate is not None:
            return False

        await db.activity_logs.insert_one(
            {
                "action": action,
                "description": description,
                "user_id": user_id,
                "project_id": project_id,
                "created_at": now_iso,
            }
        )
        return True
    except PyMongoError as exc:
        logger.error(
            "Non-fatal activity log failure for user=%s action=%s: %s",
            user_id,
            action,
            type(exc).__name__,
        )
        return False


def serialize_activity(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "action": doc.get("action", ""),
        "description": doc.get("description", ""),
        "user_id": doc.get("user_id", ""),
        "project_id": doc.get("project_id"),
        "created_at": doc.get("created_at", ""),
    }
