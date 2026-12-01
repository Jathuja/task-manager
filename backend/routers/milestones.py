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
from schemas.milestone import MilestoneCreate, MilestoneResponse, MilestoneUpdate
from services.activity_service import log_activity

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/milestones", tags=["milestones"])


def milestone_helper(milestone: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": str(milestone["_id"]),
        "name": milestone["name"],
        "project_id": milestone["project_id"],
        "status": milestone.get("status", "Pending"),
        "due_date": milestone.get("due_date"),
        "created_at": milestone.get("created_at", ""),
    }


async def _verify_owned_project(db: DatabaseManager, project_id: str, username: str) -> dict[str, Any]:
    if not ObjectId.is_valid(project_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid project ID format")
    project = await db.projects.find_one({"_id": ObjectId(project_id), "owner_id": username})
    if project is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return project


@router.get("", response_model=list[MilestoneResponse], summary="List milestones for owned projects")
async def get_milestones(
    project_id: Optional[str] = Query(default=None, max_length=64),
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict[str, Any]]:
    username = current_user["username"]
    if project_id is not None and project_id.strip():
        clean_pid = project_id.strip()
        await _verify_owned_project(db, clean_pid, username)
        query: dict[str, Any] = {"project_id": clean_pid}
    else:
        owned_ids = [
            str(proj["_id"])
            async for proj in db.projects.find({"owner_id": username}, projection={"_id": 1})
        ]
        if not owned_ids:
            return []
        query = {"project_id": {"$in": owned_ids}}

    cursor = db.milestones.find(query).sort([("created_at", 1), ("_id", 1)])
    return [milestone_helper(milestone) async for milestone in cursor]


@router.post(
    "",
    response_model=MilestoneResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a milestone inside an owned project",
)
async def create_milestone(
    milestone: MilestoneCreate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    username = current_user["username"]
    await _verify_owned_project(db, milestone.project_id, username)

    now_iso = utcnow().isoformat()
    new_milestone = {
        "name": milestone.name,
        "project_id": milestone.project_id,
        "owner_id": username,
        "status": milestone.status,
        "due_date": milestone.due_date,
        "created_at": now_iso,
        "updated_at": now_iso,
    }
    result = await db.milestones.insert_one(new_milestone)
    new_milestone["_id"] = result.inserted_id

    await log_activity(
        db,
        action="Milestone Created",
        description=f"Created milestone '{new_milestone['name']}'",
        user_id=username,
        project_id=milestone.project_id,
    )
    return milestone_helper(new_milestone)


@router.put(
    "/{milestone_id}",
    response_model=MilestoneResponse,
    summary="Update a milestone owned by the user",
)
async def update_milestone(
    milestone_id: str,
    milestone_update: MilestoneUpdate,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, Any]:
    if not ObjectId.is_valid(milestone_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid milestone ID format"
        )
    obj_id = ObjectId(milestone_id)
    username = current_user["username"]

    existing = await db.milestones.find_one({"_id": obj_id})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
    await _verify_owned_project(db, existing["project_id"], username)

    fields_set = milestone_update.model_fields_set
    update_fields: dict[str, Any] = {}
    for required_field in ("name", "status"):
        if required_field in fields_set:
            val = getattr(milestone_update, required_field)
            if val is None:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Field '{required_field}' cannot be null.",
                )
            update_fields[required_field] = val
    if "due_date" in fields_set:
        update_fields["due_date"] = milestone_update.due_date

    if update_fields:
        update_fields["updated_at"] = utcnow().isoformat()
        updated = await db.milestones.find_one_and_update(
            {"_id": obj_id},
            {"$set": update_fields},
            return_document=ReturnDocument.AFTER,
        )
        assert updated is not None
    else:
        updated = existing

    await log_activity(
        db,
        action="Milestone Updated",
        description=f"Updated milestone '{updated['name']}'",
        user_id=username,
        project_id=updated["project_id"],
    )
    return milestone_helper(updated)


@router.delete(
    "/{milestone_id}",
    summary="Delete a milestone and safely detach it from associated tasks",
)
async def delete_milestone(
    milestone_id: str,
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> dict[str, str]:
    if not ObjectId.is_valid(milestone_id):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid milestone ID format"
        )
    obj_id = ObjectId(milestone_id)
    username = current_user["username"]

    existing = await db.milestones.find_one({"_id": obj_id})
    if existing is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
    await _verify_owned_project(db, existing["project_id"], username)

    if await db.supports_transactions():

        async def _txn_delete(session: Any) -> bool:
            await db.tasks.update_many(
                {"user_id": username, "milestone_id": milestone_id},
                {"$set": {"milestone_id": None}},
                session=session,
            )
            res = await db.milestones.delete_one({"_id": obj_id}, session=session)
            return res.deleted_count == 1

        deleted = await db.run_in_transaction(_txn_delete)
        if not deleted:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
    else:
        affected_task_ids = [
            t["_id"]
            async for t in db.tasks.find(
                {"user_id": username, "milestone_id": milestone_id}, projection={"_id": 1}
            )
        ]
        try:
            if affected_task_ids:
                await db.tasks.update_many(
                    {"_id": {"$in": affected_task_ids}},
                    {"$set": {"milestone_id": None}},
                )
            res = await db.milestones.delete_one({"_id": obj_id})
            if res.deleted_count != 1:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Milestone not found")
        except HTTPException:
            if affected_task_ids:
                await db.tasks.update_many(
                    {"_id": {"$in": affected_task_ids}},
                    {"$set": {"milestone_id": milestone_id}},
                )
            raise
        except PyMongoError as exc:
            logger.error("Failed deleting milestone %s: %s", milestone_id, type(exc).__name__)
            if affected_task_ids:
                try:
                    await db.tasks.update_many(
                        {"_id": {"$in": affected_task_ids}},
                        {"$set": {"milestone_id": milestone_id}},
                    )
                except PyMongoError:
                    pass
            raise ServiceUnavailableError("Failed to delete milestone cleanly.") from exc

    await log_activity(
        db,
        action="Milestone Deleted",
        description=f"Deleted milestone '{existing['name']}'",
        user_id=username,
        project_id=existing["project_id"],
    )
    return {"message": "Milestone deleted successfully"}
