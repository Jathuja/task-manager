from __future__ import annotations

from datetime import datetime
from typing import Optional

from bson import ObjectId
from pydantic import BaseModel, ConfigDict, Field, field_validator

MILESTONE_STATUS_MAP = {
    "pending": "Pending",
    "in progress": "In Progress",
    "in-progress": "In Progress",
    "in_progress": "In Progress",
    "inprogress": "In Progress",
    "completed": "Completed",
    "done": "Completed",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
}


def normalize_milestone_status(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Status must be a string.")
    normalized = MILESTONE_STATUS_MAP.get(value.strip().lower())
    if not normalized:
        raise ValueError("Status must be one of: Pending, In Progress, Completed, Cancelled.")
    return normalized


def validate_due_date_str(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Due date must be a string in YYYY-MM-DD format.")
    cleaned = value.strip()
    if not cleaned:
        return None
    try:
        parsed = datetime.strptime(cleaned, "%Y-%m-%d")
    except ValueError as exc:
        raise ValueError("Due date must be a valid calendar date in YYYY-MM-DD format.") from exc
    return parsed.strftime("%Y-%m-%d")


class MilestoneCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=120)
    project_id: str = Field(..., min_length=1, max_length=64)
    status: str = Field(default="Pending", max_length=30)
    due_date: Optional[str] = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Milestone name cannot be empty.")
        return cleaned

    @field_validator("project_id")
    @classmethod
    def validate_project_id(cls, value: str) -> str:
        cleaned = value.strip()
        if not ObjectId.is_valid(cleaned):
            raise ValueError("Invalid project ID format.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return normalize_milestone_status(value)

    @field_validator("due_date", mode="before")
    @classmethod
    def validate_due_date(cls, value: Optional[str]) -> Optional[str]:
        return validate_due_date_str(value)


class MilestoneUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    status: Optional[str] = Field(default=None, max_length=30)
    due_date: Optional[str] = Field(default=None, max_length=20)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Milestone name cannot be empty.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_milestone_status(value)

    @field_validator("due_date", mode="before")
    @classmethod
    def validate_due_date(cls, value: Optional[str]) -> Optional[str]:
        return validate_due_date_str(value)


class MilestoneResponse(BaseModel):
    id: str
    name: str
    project_id: str
    status: str
    due_date: Optional[str] = None
    created_at: str
