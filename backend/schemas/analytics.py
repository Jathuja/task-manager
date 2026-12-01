from __future__ import annotations

from pydantic import BaseModel


class MonthlyTaskCount(BaseModel):
    name: str
    task: int
    month: int
    year: int


class HealthResponse(BaseModel):
    status: str


class ReadinessResponse(BaseModel):
    status: str
    database: str
