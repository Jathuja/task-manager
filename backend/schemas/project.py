from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

PROJECT_PRIORITY_MAP = {
    "low": "Low",
    "🟢 low": "Low",
    "medium": "Medium",
    "🟡 medium": "Medium",
    "high": "High",
    "🔴 high": "High",
}

PROJECT_STATUS_MAP = {
    "planning": "Planning",
    "in progress": "In Progress",
    "in-progress": "In Progress",
    "in_progress": "In Progress",
    "inprogress": "In Progress",
    "on hold": "On Hold",
    "on-hold": "On Hold",
    "on_hold": "On Hold",
    "completed": "Completed",
    "done": "Completed",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
}


def normalize_project_priority(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Priority must be a string.")
    normalized = PROJECT_PRIORITY_MAP.get(value.strip().lower())
    if not normalized:
        raise ValueError("Priority must be one of: Low, Medium, High.")
    return normalized


def normalize_project_status(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Status must be a string.")
    normalized = PROJECT_STATUS_MAP.get(value.strip().lower())
    if not normalized:
        raise ValueError("Status must be one of: Planning, In Progress, On Hold, Completed, Cancelled.")
    return normalized


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="General", min_length=1, max_length=60)
    description: Optional[str] = Field(default=None, max_length=2000)
    priority: str = Field(default="Medium", max_length=30)
    status: str = Field(default="Planning", max_length=30)

    @field_validator("name", "category")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Description must be a string.")
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: str) -> str:
        return normalize_project_priority(value)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return normalize_project_status(value)


class ProjectUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    category: Optional[str] = Field(default=None, min_length=1, max_length=60)
    description: Optional[str] = Field(default=None, max_length=2000)
    priority: Optional[str] = Field(default=None, max_length=30)
    status: Optional[str] = Field(default=None, max_length=30)

    @field_validator("name", "category")
    @classmethod
    def validate_optional_text(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned

    @field_validator("description", mode="before")
    @classmethod
    def normalize_description(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("Description must be a string.")
        cleaned = value.strip()
        return cleaned if cleaned else None

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_project_priority(value)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_project_status(value)


class ProjectResponse(BaseModel):
    id: str
    name: str
    category: str
    description: Optional[str] = None
    priority: str
    status: str
    owner_id: str
    created_at: str
