from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from bson import ObjectId
from fastapi import HTTPException, status
from pymongo.errors import DuplicateKeyError, PyMongoError

from core.config import Settings
from core.database import DatabaseManager
from schemas.task import TASK_STATUS_MAP
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)


def serialize_alert(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(doc["_id"]),
        "alert_id": doc.get("alert_id", str(doc["_id"])),
        "user_id": doc["user_id"],
        "title": doc.get("title", "Alert"),
        "message": doc.get("message", ""),
        "type": doc.get("type", "info"),
        "is_read": bool(doc.get("is_read", False)),
        "created_at": doc.get("created_at", ""),
        "task_id": doc.get("task_id"),
    }


def _normalize_status(value: Any) -> str:
    if not isinstance(value, str):
        return "todo"
    return TASK_STATUS_MAP.get(value.strip().lower(), value.strip().lower())


async def evaluate_deadline_alerts(
    db: DatabaseManager,
    settings: Settings,
    *,
    user_id: Optional[str] = None,
    now: Optional[datetime] = None,
) -> int:
    """Evaluate task deadlines and persist idempotent overdue/approaching alerts.

    Uses `settings.tz` for date-only `YYYY-MM-DD` deadline boundaries, cleans up
    alerts for completed tasks or obsolete due dates, and preserves dismissed flags.
    Returns count of newly created alerts.
    """
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)

    local_now = current_utc.astimezone(settings.tz)
    today_date = local_now.date()
    tomorrow_date = today_date + timedelta(days=1)
    now_iso = current_utc.isoformat()

    query: dict[str, Any] = {"due_date": {"$type": "string", "$ne": ""}}
    if user_id is not None:
        query["user_id"] = user_id

    created_count = 0
    async for task in db.tasks.find(query):
        task_user = task.get("user_id")
        if not task_user:
            continue
        task_id = task.get("id")
        task_key = str(task.get("task_key") or task_id)
        task_status = _normalize_status(task.get("status", "todo"))

        if task_status == "done":
            # Remove stale unresolved deadline alerts for completed tasks
            await db.alerts.delete_many(
                {
                    "user_id": task_user,
                    "task_key": task_key,
                    "kind": {"$in": ["overdue", "approaching"]},
                }
            )
            continue

        due_str = str(task.get("due_date", "")).strip()
        try:
            due_date = datetime.strptime(due_str, "%Y-%m-%d").date()
        except ValueError:
            continue

        kind: Optional[str] = None
        title = ""
        message = ""
        alert_type = "info"
        if due_date < today_date:
            kind = "overdue"
            title = "Task Overdue"
            message = f"Task '{task.get('title', 'Untitled')}' is overdue."
            alert_type = "warning"
        elif today_date <= due_date <= tomorrow_date:
            kind = "approaching"
            title = "Deadline Approaching"
            message = f"Task '{task.get('title', 'Untitled')}' is due soon."
            alert_type = "info"

        if kind is None:
            # Due date was moved beyond tomorrow; remove obsolete deadline alerts
            await db.alerts.delete_many(
                {
                    "user_id": task_user,
                    "task_key": task_key,
                    "kind": {"$in": ["overdue", "approaching"]},
                }
            )
            continue

        alert_key = f"{kind}:{task_key}:{due_str}"
        legacy_alert_id = f"{kind}_{task_id}"

        # Clean up stale deadline alerts for this task when due date or overdue/approaching status changed
        await db.alerts.delete_many(
            {
                "user_id": task_user,
                "task_key": task_key,
                "kind": {"$in": ["overdue", "approaching"]},
                "alert_key": {"$ne": alert_key},
            }
        )

        doc_on_insert = {
            "alert_id": legacy_alert_id,
            "alert_key": alert_key,
            "user_id": task_user,
            "task_id": task_id,
            "task_key": task_key,
            "kind": kind,
            "due_date": due_str,
            "title": title,
            "message": message,
            "type": alert_type,
            "is_read": False,
            "dismissed": False,
            "created_at": now_iso,
        }
        try:
            res = await db.alerts.update_one(
                {"user_id": task_user, "alert_key": alert_key},
                {"$setOnInsert": doc_on_insert},
                upsert=True,
            )
            if res.upserted_id is not None:
                created_count += 1
        except DuplicateKeyError:
            # Another concurrent evaluator created the exact same alert first
            pass

    return created_count


async def record_task_update_notification(
    db: DatabaseManager,
    ws_manager: ConnectionManager,
    *,
    user_id: str,
    task_id: int | str,
    task_title: str,
    task_status: str,
) -> None:
    """Persist a task-update notification before sending it over active WebSockets."""
    now_iso = datetime.now(timezone.utc).isoformat()
    task_key = str(task_id)
    alert_key = f"task_update:{task_key}:{uuid.uuid4().hex}"
    message = f"Task '{task_title}' was updated."

    alert_doc = {
        "alert_id": f"task_update_{task_key}",
        "alert_key": alert_key,
        "user_id": user_id,
        "task_id": task_id,
        "task_key": task_key,
        "kind": "task_update",
        "title": "Task Updated",
        "message": message,
        "type": "task_update",
        "is_read": False,
        "dismissed": False,
        "created_at": now_iso,
    }
    inserted_id: Optional[str] = None
    try:
        res = await db.alerts.insert_one(alert_doc)
        inserted_id = str(res.inserted_id)
    except PyMongoError as exc:
        logger.error("Failed persisting task update notification: %s", type(exc).__name__)

    payload = json.dumps(
        {
            "id": inserted_id or f"transient_{uuid.uuid4().hex}",
            "type": "task_update",
            "title": "Task Updated",
            "message": message,
            "task_id": task_id,
            "status": task_status,
            "created_at": now_iso,
        }
    )
    try:
        await ws_manager.send_personal_message(payload, user_id)
    except Exception as exc:
        logger.warning("Failed pushing WebSocket notification: %s", type(exc).__name__)


async def cleanup_task_alerts(
    db: DatabaseManager, user_id: str, task_key: str, session: Any = None
) -> None:
    await db.alerts.delete_many({"user_id": user_id, "task_key": task_key}, session=session)


async def list_user_alerts(
    db: DatabaseManager, settings: Settings, user_id: str, limit: int = 50
) -> list[dict[str, Any]]:
    await evaluate_deadline_alerts(db, settings, user_id=user_id)
    cursor = (
        db.alerts.find({"user_id": user_id, "dismissed": {"$ne": True}})
        .sort([("created_at", -1), ("_id", -1)])
        .limit(limit)
    )
    return [serialize_alert(doc) async for doc in cursor]


async def mark_alert_read(db: DatabaseManager, user_id: str, alert_id: str) -> dict[str, Any]:
    if not ObjectId.is_valid(alert_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid alert ID format")
    updated = await db.alerts.find_one_and_update(
        {"_id": ObjectId(alert_id), "user_id": user_id, "dismissed": {"$ne": True}},
        {"$set": {"is_read": True}},
        return_document=True,
    )
    if updated is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")
    return serialize_alert(updated)


async def dismiss_alert(db: DatabaseManager, user_id: str, alert_id: str) -> None:
    if not ObjectId.is_valid(alert_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid alert ID format")
    now_iso = datetime.now(timezone.utc).isoformat()
    res = await db.alerts.update_one(
        {"_id": ObjectId(alert_id), "user_id": user_id, "dismissed": {"$ne": True}},
        {"$set": {"dismissed": True, "dismissed_at": now_iso}},
    )
    if res.matched_count == 0:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found")


async def clear_user_alerts(db: DatabaseManager, user_id: str) -> int:
    now_iso = datetime.now(timezone.utc).isoformat()
    # Keep dismissed deadline alerts as tombstones so unchanged deadlines do not immediately regenerate
    res_deadline = await db.alerts.update_many(
        {
            "user_id": user_id,
            "kind": {"$in": ["overdue", "approaching"]},
            "dismissed": {"$ne": True},
        },
        {"$set": {"dismissed": True, "dismissed_at": now_iso}},
    )
    res_other = await db.alerts.delete_many(
        {"user_id": user_id, "kind": {"$nin": ["overdue", "approaching"]}}
    )
    return int(res_deadline.modified_count) + int(res_other.deleted_count)


async def _try_acquire_scheduler_lease(db: DatabaseManager, lease_seconds: int) -> bool:
    now = datetime.now(timezone.utc)
    lease_until = now + timedelta(seconds=max(5, lease_seconds))
    try:
        doc = await db.migrations.find_one_and_update(
            {
                "_id": "deadline_alert_scheduler_lease",
                "$or": [{"lease_until": {"$lte": now}}, {"lease_until": {"$exists": False}}],
            },
            {"$set": {"lease_until": lease_until, "updated_at": now}},
            upsert=True,
            return_document=True,
        )
        return doc is not None
    except DuplicateKeyError:
        return False
    except PyMongoError as exc:
        logger.warning("Scheduler lease acquisition failed: %s", type(exc).__name__)
        return False


async def deadline_scheduler_loop(
    db: DatabaseManager, settings: Settings, stop_event: asyncio.Event
) -> None:
    """Periodic background evaluator for overdue and approaching task deadlines."""
    interval = settings.alert_scheduler_interval_seconds
    lease_seconds = max(10, interval - 5)
    while not stop_event.is_set():
        try:
            if await _try_acquire_scheduler_lease(db, lease_seconds):
                created = await evaluate_deadline_alerts(db, settings)
                if created:
                    logger.info("Scheduled deadline check created %d alert(s).", created)
        except Exception as exc:
            logger.error("Deadline alert scheduler tick failed: %s", type(exc).__name__)

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=interval)
        except asyncio.TimeoutError:
            continue
