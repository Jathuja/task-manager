from __future__ import annotations

from typing import Any, Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, status

from core.database import DatabaseManager, get_db_manager
from core.security import get_current_user
from schemas.activity import ActivityResponse
from services.activity_service import serialize_activity

router = APIRouter(prefix="/api/v1/activity", tags=["activity"])


@router.get("", response_model=list[ActivityResponse], summary="List recent user activity")
async def get_activity(
    project_id: Optional[str] = Query(default=None, max_length=64),
    limit: int = Query(default=20, ge=1, le=100),
    skip: int = Query(default=0, ge=0, le=10000),
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict[str, Any]]:
    username = current_user["username"]
    query: dict[str, Any] = {"user_id": username}

    if project_id is not None and project_id.strip():
        clean_pid = project_id.strip()
        if not ObjectId.is_valid(clean_pid):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid project ID format"
            )
        project = await db.projects.find_one({"_id": ObjectId(clean_pid), "owner_id": username})
        if project is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
        query["project_id"] = clean_pid

    cursor = db.activity_logs.find(query).sort([("created_at", -1), ("_id", -1)]).skip(skip).limit(limit)
    return [serialize_activity(doc) async for doc in cursor]
