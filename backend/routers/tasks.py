from __future__ import annotations

import logging
import secrets
import time
from typing import Any, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core.config import Settings
from core.database import DatabaseManager, get_db_manager
from core.exceptions import ConflictError
from core.security import get_app_settings, get_current_user, utcnow
from routers.dependencies import get_ws_manager
from schemas.task import (
    TASK_STATUS_MAP,
    TaskCategoryProgress,
    TaskCreate,
    TaskReorderRequest,
    TaskResponse,
    TaskUpdate,
)
from services.activity_service import log_activity
from services.alert_service import (
    cleanup_task_alerts,
    evaluate_deadline_alerts,
    record_task_update_notification,
)
from services.websocket_manager import ConnectionManager

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/tasks", tags=["tasks"])


def task_helper(task: dict[str, Any]) -> dict[str, Any]:
    raw_status = task.get("status", "todo")
    normalized_status = (
        TASK_STATUS_MAP.get(raw_status.strip().lower(), raw_status)
        if isinstance(raw_status, str)
        else "todo"
    )
    return {
        "id": task["id"],
        "title": task["title"],
        "description": task.get("description"),
        "status": normalized_status,
        "priority": task.get("priority", "medium"),
        "due_date": task.get("due_date"),
        "project_id": task.get("project_id"),
        "milestone_id": task.get("milestone_id"),
        "category": task.get("category"),
        "order": task.get("order") if task.get("order") is not None else 0,
        "assignee_id": task.get("assignee_id"),
        "created_at": task.get("created_at"),
    }


def _generate_task_id() -> int:
    return int(time.time() * 1000) * 1000 + secrets.randbelow(1000)


def resolve_task_query(username: str, task_id: str) -> dict[str, Any]:
    if not task_id or task_id != task_id.strip() or len(task_id) > 128:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid task ID format")
    or_clauses: list[dict[str, Any]] = [{"task_key": task_id}, {"id": task_id}]
    if task_id.isdigit() and str(int(task_id)) == task_id:
        or_clauses.append({"id": int(task_id)})
    return {"user_id": username, "$or": or_clauses}


async def _validate_project_and_milestone(
    db: DatabaseManager,
    username: str,
    project_id: Optional[str],
    milestone_id: Optional[str],
) -> None:
    if milestone_id is not None and project_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A milestone cannot be assigned without a valid project.",
        )

    if project_id is not None:
        if not ObjectId.is_valid(project_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid project ID format"
            )
        project = await db.projects.find_one({"_id": ObjectId(project_id), "owner_id": username})
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if milestone_id is not None:
        if not ObjectId.is_valid(milestone_id):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid milestone ID format"
            )
        milestone = await db.milestones.find_one({"_id": ObjectId(milestone_id)})
        if milestone is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
        milestone_project = await db.projects.find_one(
            {"_id": ObjectId(milestone["project_id"]), "owner_id": username}
        )
        if milestone_project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
        if milestone["project_id"] != project_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selected milestone does not belong to the selected project.",
            )


@router.get("", response_model=list[TaskResponse], summary="List tasks owned by the user")
async def get_tasks(
    project_id: Optional[str] = Query(default=None, max_length=64),
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict[str, Any]]:
    username = current_user["username"]
    query: dict[str, Any] = {"user_id": username}
    if project_id is not None and project_id.strip():
        clean_pid = project_id.strip()
        await _validate_project_and_milestone(db, username, clean_pid, None)
        query["project_id"] = clean_pid

    cursor = db.tasks.find(query).sort([("status", 1), ("order", 1), ("created_at", 1), ("_id", 1)])
    return [task_helper(task) async for task in cursor]


@router.post(
    "",
    response_model=TaskResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new task",
)
async def add_task(
    task: TaskCreate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> dict[str, Any]:
    username = current_user["username"]
    await _validate_project_and_milestone(db, username, task.project_id, task.milestone_id)

    task_id = task.id if task.id is not None else _generate_task_id()
    task_key = str(task_id)
    existing = await db.tasks.find_one(resolve_task_query(username, task_key))
    if existing is not None:
        raise ConflictError("Task with this ID already exists")

    now_iso = utcnow().isoformat()
    task_dict = task.model_dump()
    task_dict["id"] = task_id
    task_dict["task_key"] = task_key
    task_dict["order"] = task_dict.get("order") if task_dict.get("order") is not None else 0
    task_dict["user_id"] = username
    task_dict["created_at"] = now_iso
    task_dict["updated_at"] = now_iso

    try:
        await db.tasks.insert_one(task_dict)
    except DuplicateKeyError as exc:
        raise ConflictError("Task with this ID already exists") from exc

    if task_dict.get("project_id"):
        await log_activity(
            db,
            action="Task Created",
            description=f"Created task '{task_dict['title']}'",
            user_id=username,
            project_id=task_dict["project_id"],
        )

    if task_dict.get("due_date") and task_dict.get("status") != "done":
        try:
            await evaluate_deadline_alerts(db, settings, user_id=username)
        except Exception as exc:
            logger.warning("Non-fatal alert evaluation failure on task create: %s", type(exc).__name__)

    return task_helper(task_dict)


@router.put(
    "/reorder",
    response_model=list[TaskResponse],
    summary="Persist Kanban task ordering and optional status moves",
)
async def reorder_tasks(
    payload: TaskReorderRequest,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
) -> list[dict[str, Any]]:
    username = current_user["username"]
    seen_keys: set[str] = set()
    resolved_items: list[tuple[dict[str, Any], int, Optional[str]]] = []

    for item in payload.items:
        key = str(item.id)
        if key in seen_keys:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Duplicate task ID '{key}' in reorder request.",
            )
        seen_keys.add(key)
        existing = await db.tasks.find_one(resolve_task_query(username, key))
        if existing is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Task '{key}' not found")
        resolved_items.append((existing, item.order, item.status))

    now_iso = utcnow().isoformat()

    async def _apply_reorder(session: Any) -> list[dict[str, Any]]:
        updated_docs: list[dict[str, Any]] = []
        for existing, order_val, status_val in resolved_items:
            fields: dict[str, Any] = {"order": order_val, "updated_at": now_iso}
            if status_val is not None:
                fields["status"] = status_val
            doc = await db.tasks.find_one_and_update(
                {"_id": existing["_id"], "user_id": username},
                {"$set": fields},
                return_document=ReturnDocument.AFTER,
                session=session,
            )
            if doc is not None:
                updated_docs.append(doc)
        return updated_docs

    updated_docs = await db.run_in_transaction(_apply_reorder)
    try:
        await evaluate_deadline_alerts(db, settings, user_id=username)
    except Exception as exc:
        logger.warning("Non-fatal alert evaluation failure on reorder: %s", type(exc).__name__)

    return [task_helper(doc) for doc in updated_docs]


@router.get(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Get a single task owned by the user",
)
async def get_task(
    task_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if task_id == "progress":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    task = await db.tasks.find_one(resolve_task_query(current_user["username"], task_id))
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")
    return task_helper(task)


@router.put(
    "/{task_id}",
    response_model=TaskResponse,
    summary="Update a task while preserving omitted fields (including milestone_id)",
)
async def update_task(
    task_id: str,
    task_update: TaskUpdate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
    settings: Settings = Depends(get_app_settings),
    ws_manager: ConnectionManager = Depends(get_ws_manager),
) -> dict[str, Any]:
    username = current_user["username"]
    query = resolve_task_query(username, task_id)
    existing = await db.tasks.find_one(query)
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    fields_set = task_update.model_fields_set
    update_fields: dict[str, Any] = {}

    for required_field in ("title", "status", "priority"):
        if required_field in fields_set:
            val = getattr(task_update, required_field)
            if val is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Field '{required_field}' cannot be null.",
                )
            update_fields[required_field] = val

    for optional_field in ("description", "due_date", "category", "assignee_id"):
        if optional_field in fields_set:
            update_fields[optional_field] = getattr(task_update, optional_field)

    if "order" in fields_set and task_update.order is not None:
        update_fields["order"] = task_update.order

    effective_project_id = (
        task_update.project_id if "project_id" in fields_set else existing.get("project_id")
    )
    if "milestone_id" in fields_set:
        effective_milestone_id = task_update.milestone_id
    elif "project_id" in fields_set and task_update.project_id != existing.get("project_id"):
        effective_milestone_id = None
        update_fields["milestone_id"] = None
    else:
        effective_milestone_id = existing.get("milestone_id")

    await _validate_project_and_milestone(db, username, effective_project_id, effective_milestone_id)

    if "project_id" in fields_set:
        update_fields["project_id"] = effective_project_id
    if "milestone_id" in fields_set:
        update_fields["milestone_id"] = effective_milestone_id

    if not existing.get("task_key"):
        update_fields["task_key"] = str(existing["id"])

    if update_fields:
        update_fields["updated_at"] = utcnow().isoformat()
        updated_task = await db.tasks.find_one_and_update(
            {"_id": existing["_id"], "user_id": username},
            {"$set": update_fields},
            return_document=ReturnDocument.AFTER,
        )
        assert updated_task is not None
    else:
        updated_task = existing

    task_data = task_helper(updated_task)

    await record_task_update_notification(
        db,
        ws_manager,
        user_id=username,
        task_id=task_data["id"],
        task_title=task_data["title"],
        task_status=task_data["status"],
    )

    try:
        await evaluate_deadline_alerts(db, settings, user_id=username)
    except Exception as exc:
        logger.warning("Non-fatal alert evaluation failure on task update: %s", type(exc).__name__)

    activity_project_id = task_data.get("project_id") or existing.get("project_id")
    if activity_project_id:
        await log_activity(
            db,
            action="Task Updated",
            description=f"Updated task '{task_data['title']}' to status '{task_data['status']}'",
            user_id=username,
            project_id=activity_project_id,
        )

    return task_data


@router.delete("/{task_id}", summary="Delete a task owned by the user")
async def delete_task(
    task_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, str]:
    username = current_user["username"]
    deleted_task = await db.tasks.find_one_and_delete(resolve_task_query(username, task_id))
    if deleted_task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    task_key = str(deleted_task.get("task_key") or deleted_task["id"])
    await cleanup_task_alerts(db, username, task_key)

    if deleted_task.get("project_id"):
        await log_activity(
            db,
            action="Task Deleted",
            description=f"Deleted task '{deleted_task['title']}'",
            user_id=username,
            project_id=deleted_task["project_id"],
        )

    return {"message": "Task deleted successfully"}


@router.get(
    "/progress/{project_id}",
    response_model=list[TaskCategoryProgress],
    summary="Aggregate task completion counts grouped by category for an owned project",
)
async def get_project_progress(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict[str, Any]]:
    username = current_user["username"]
    await _validate_project_and_milestone(db, username, project_id, None)

    pipeline = [
        {"$match": {"project_id": project_id, "user_id": username}},
        {
            "$group": {
                "_id": "$category",
                "total": {"$sum": 1},
                "completed": {
                    "$sum": {
                        "$cond": [
                            {
                                "$in": [
                                    {"$toLower": {"$ifNull": ["$status", ""]}},
                                    ["done", "completed", "complete"],
                                ]
                            },
                            1,
                            0,
                        ]
                    }
                },
            }
        },
        {"$sort": {"_id": 1}},
    ]
    cursor = await db.tasks.aggregate(pipeline)
    return await cursor.to_list(length=None)
