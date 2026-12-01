from __future__ import annotations

import logging
from typing import Any, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from core.database import DatabaseManager, get_db_manager
from core.exceptions import ServiceUnavailableError
from core.security import get_current_user, utcnow
from schemas.project import ProjectCreate, ProjectResponse, ProjectUpdate
from services.activity_service import log_activity

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/projects", tags=["projects"])


def project_helper(project: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(project["_id"]),
        "name": project["name"],
        "category": project.get("category", "General"),
        "description": project.get("description"),
        "priority": project.get("priority", "Medium"),
        "status": project.get("status", "Planning"),
        "owner_id": project["owner_id"],
        "created_at": project.get("created_at", ""),
    }


def _parse_project_oid(project_id: str) -> ObjectId:
    if not ObjectId.is_valid(project_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid project ID format")
    return ObjectId(project_id)


@router.get("", response_model=list[ProjectResponse], summary="List projects owned by the user")
async def get_projects(
    category: Optional[str] = Query(default=None, max_length=60),
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {"owner_id": current_user["username"]}
    if category and category.strip():
        query["category"] = category.strip()
    cursor = db.projects.find(query).sort([("created_at", -1), ("_id", -1)])
    return [project_helper(project) async for project in cursor]


@router.get(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Retrieve a single project owned by the user",
)
async def get_project(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    obj_id = _parse_project_oid(project_id)
    project = await db.projects.find_one({"_id": obj_id, "owner_id": current_user["username"]})
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project_helper(project)


@router.post(
    "",
    response_model=ProjectResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new project",
)
async def create_project(
    project: ProjectCreate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    now_iso = utcnow().isoformat()
    new_project = {
        "name": project.name,
        "category": project.category,
        "description": project.description,
        "priority": project.priority,
        "status": project.status,
        "owner_id": current_user["username"],
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    result = await db.projects.insert_one(new_project)
    new_project["_id"] = result.inserted_id
    await log_activity(
        db,
        action="Project Created",
        description=f"Created project '{new_project['name']}'",
        user_id=current_user["username"],
        project_id=str(result.inserted_id),
    )
    return project_helper(new_project)


@router.put(
    "/{project_id}",
    response_model=ProjectResponse,
    summary="Update a project owned by the user",
)
async def update_project(
    project_id: str,
    project_update: ProjectUpdate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    obj_id = _parse_project_oid(project_id)
    fields_set = project_update.model_fields_set
    update_fields: dict[str, Any] = {}

    for required_field in ("name", "category", "priority", "status"):
        if required_field in fields_set:
            val = getattr(project_update, required_field)
            if val is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Field '{required_field}' cannot be null.",
                )
            update_fields[required_field] = val

    if "description" in fields_set:
        update_fields["description"] = project_update.description

    if update_fields:
        update_fields["updated_at"] = utcnow().isoformat()
        updated_project = await db.projects.find_one_and_update(
            {"_id": obj_id, "owner_id": current_user["username"]},
            {"$set": update_fields},
            return_document=ReturnDocument.AFTER,
        )
    else:
        updated_project = await db.projects.find_one(
            {"_id": obj_id, "owner_id": current_user["username"]}
        )

    if updated_project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    await log_activity(
        db,
        action="Project Updated",
        description=f"Updated project '{updated_project['name']}'",
        user_id=current_user["username"],
        project_id=project_id,
    )
    return project_helper(updated_project)


@router.delete(
    "/{project_id}",
    summary="Delete a project and atomically clean up dependent tasks, milestones, and alerts",
)
async def delete_project(
    project_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, str]:
    obj_id = _parse_project_oid(project_id)
    username = current_user["username"]

    project_doc = await db.projects.find_one({"_id": obj_id, "owner_id": username})
    if project_doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    if await db.supports_transactions():

        async def _txn_delete(session: Any) -> bool:
            del_res = await db.projects.delete_one(
                {"_id": obj_id, "owner_id": username}, session=session
            )
            if del_res.deleted_count != 1:
                return False
            tasks_cursor = db.tasks.find(
                {"project_id": project_id, "user_id": username},
                projection={"id": 1, "task_key": 1},
                session=session,
            )
            task_keys = [str(t.get("task_key") or t["id"]) async for t in tasks_cursor]
            await db.tasks.delete_many({"project_id": project_id, "user_id": username}, session=session)
            await db.milestones.delete_many({"project_id": project_id}, session=session)
            if task_keys:
                await db.alerts.delete_many(
                    {"user_id": username, "task_key": {"$in": task_keys}}, session=session
                )
            return True

        deleted = await db.run_in_transaction(_txn_delete)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    else:
        tasks_snapshot = await db.tasks.find({"project_id": project_id, "user_id": username}).to_list(
            length=None
        )
        milestones_snapshot = await db.milestones.find({"project_id": project_id}).to_list(length=None)
        task_keys = [str(t.get("task_key") or t["id"]) for t in tasks_snapshot]
        alerts_snapshot = (
            await db.alerts.find({"user_id": username, "task_key": {"$in": task_keys}}).to_list(
                length=None
            )
            if task_keys
            else []
        )

        deleted_project = False
        deleted_tasks = False
        deleted_milestones = False
        try:
            del_res = await db.projects.delete_one({"_id": obj_id, "owner_id": username})
            if del_res.deleted_count != 1:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
            deleted_project = True

            if tasks_snapshot:
                await db.tasks.delete_many({"project_id": project_id, "user_id": username})
            deleted_tasks = True

            if milestones_snapshot:
                await db.milestones.delete_many({"project_id": project_id})
            deleted_milestones = True

            if task_keys:
                await db.alerts.delete_many({"user_id": username, "task_key": {"$in": task_keys}})
        except HTTPException:
            raise
        except PyMongoError as exc:
            logger.error("Dependent cleanup failed during project delete: %s", type(exc).__name__)
            try:
                if deleted_milestones and milestones_snapshot:
                    await db.milestones.insert_many(milestones_snapshot)
                if deleted_tasks and tasks_snapshot:
                    await db.tasks.insert_many(tasks_snapshot)
                if deleted_project:
                    await db.projects.insert_one(project_doc)
                if alerts_snapshot:
                    for alert in alerts_snapshot:
                        await db.alerts.replace_one({"_id": alert["_id"]}, alert, upsert=True)
            except PyMongoError as rollback_exc:
                logger.critical(
                    "Compensating rollback failed during project delete project_id=%s: %s",
                    project_id,
                    type(rollback_exc).__name__,
                )
            raise ServiceUnavailableError(
                "Failed to delete project cleanly; changes were rolled back."
            ) from exc

    await log_activity(
        db,
        action="Project Deleted",
        description=f"Deleted project '{project_doc['name']}'",
        user_id=username,
        project_id=project_id,
    )
    return {"message": "Project and associated records deleted successfully"}
