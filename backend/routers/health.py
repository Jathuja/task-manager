from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException, status

from core.database import DatabaseManager, get_db_manager
from schemas.analytics import HealthResponse, ReadinessResponse

router = APIRouter(tags=["health"])


@router.get("/", summary="API root")
async def read_root() -> dict[str, str]:
    return {"message": "PlanNex API is running!"}


@router.get("/healthz", response_model=HealthResponse, summary="Process liveness probe")
async def healthz() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get(
    "/readyz",
    response_model=ReadinessResponse,
    responses={503: {"description": "Database dependency is unavailable"}},
    summary="Dependency readiness probe",
)
async def readyz(db: DatabaseManager = Depends(get_db_manager)) -> ReadinessResponse:
    try:
        healthy = await asyncio.wait_for(db.ping(), timeout=2.0)
    except asyncio.TimeoutError:
        healthy = False
    if not healthy:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database is not ready.",
        )
    return ReadinessResponse(status="ready", database="ok")
