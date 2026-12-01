from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends

from core.database import DatabaseManager, get_db_manager
from core.security import get_current_user
from schemas.analytics import MonthlyTaskCount

logger = logging.getLogger(__name__)

router = APIRouter(tags=["analytics"])


def compute_last_six_calendar_months(now: Optional[datetime] = None) -> list[dict]:
    """Return the last 6 distinct calendar months ending with `now`'s month."""
    ref = now or datetime.now(timezone.utc)
    total_months = ref.year * 12 + (ref.month - 1)
    months: list[dict] = []
    for offset in range(5, -1, -1):
        target = total_months - offset
        year, zero_month = divmod(target, 12)
        month = zero_month + 1
        label = datetime(year, month, 1, tzinfo=timezone.utc).strftime("%b")
        months.append({"name": label, "task": 0, "month": month, "year": year})
    return months


def _parse_created_at(value: object) -> Optional[datetime]:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        if cleaned.endswith("Z"):
            cleaned = cleaned[:-1] + "+00:00"
        dt = datetime.fromisoformat(cleaned)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


@router.get(
    "/analytics/monthly-tasks",
    response_model=list[MonthlyTaskCount],
    summary="Aggregate user tasks created across the last 6 distinct calendar months",
)
async def get_monthly_analytics(
    current_user: dict = Depends(get_current_user),
    db: DatabaseManager = Depends(get_db_manager),
) -> list[dict]:
    months_data = compute_last_six_calendar_months()
    bucket_by_ym = {(m["year"], m["month"]): m for m in months_data}

    cursor = db.tasks.find(
        {"user_id": current_user["username"]},
        projection={"created_at": 1, "id": 1},
    )
    async for task in cursor:
        raw_created = task.get("created_at")
        if raw_created is None:
            continue
        try:
            dt = _parse_created_at(raw_created)
        except (ValueError, TypeError):
            logger.warning(
                "Skipping task with invalid created_at timestamp task_id=%r user=%s",
                task.get("id"),
                current_user["username"],
            )
            continue
        if dt is None:
            continue
        dt_utc = dt.astimezone(timezone.utc)
        bucket = bucket_by_ym.get((dt_utc.year, dt_utc.month))
        if bucket is not None:
            bucket["task"] += 1

    return months_data
