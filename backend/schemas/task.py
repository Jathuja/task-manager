from __future__ import annotations

import re
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.milestone import validate_due_date_str

TASK_STATUS_MAP = {
    "todo": "todo",
    "to-do": "todo",
    "to_do": "todo",
    "to do": "todo",
    "pending": "todo",
    "in-progress": "in-progress",
    "inprogress": "in-progress",
    "in_progress": "in-progress",
    "in progress": "in-progress",
    "done": "done",
    "completed": "done",
    "complete": "done",
}

TASK_PRIORITY_MAP = {
    "low": "low",
    "🟢 low": "low",
    "medium": "medium",
    "🟡 medium": "medium",
    "high": "high",
    "🔴 high": "high",
}

VALID_STRING_TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")


def normalize_task_status(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Status must be a string.")
    normalized = TASK_STATUS_MAP.get(value.strip().lower())
    if not normalized:
        raise ValueError("Task status must be one of: todo, in-progress, done.")
    return normalized


def normalize_task_priority(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Priority must be a string.")
    normalized = TASK_PRIORITY_MAP.get(value.strip().lower())
    if not normalized:
        raise ValueError("Task priority must be one of: low, medium, high.")
    return normalized


def validate_task_id_value(value: int | str) -> int | str:
    if isinstance(value, bool):
        raise ValueError("Task ID cannot be a boolean.")
    if isinstance(value, int):
        if value < 0 or value > 9_999_999_999_999_999:
            raise ValueError("Numeric task ID is out of allowed range.")
        return value
    if isinstance(value, str):
        if value != value.strip() or not VALID_STRING_TASK_ID_RE.match(value):
            raise ValueError(
                "String task ID must be 1-128 safe characters (letters, digits, '.', '_', '-')."
            )
        return value
    raise ValueError("Task ID must be an integer or string.")


def _clean_optional_str(value: Optional[str], max_len: int) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("Expected string value.")
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_len:
        raise ValueError(f"Value exceeds maximum length of {max_len}.")
    return cleaned


class TaskBase(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    status: str = Field(default="todo", max_length=32)
    priority: str = Field(default="medium", max_length=32)
    due_date: Optional[str] = Field(default=None, max_length=20)
    project_id: Optional[str] = Field(default=None, max_length=64)
    milestone_id: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=60)
    order: Optional[int] = Field(default=0, ge=0, le=1_000_000)
    assignee_id: Optional[str] = Field(default=None, max_length=64)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: str) -> str:
        return normalize_task_status(value)

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: str) -> str:
        return normalize_task_priority(value)

    @field_validator("due_date", mode="before")
    @classmethod
    def validate_due_date(cls, value: Optional[str]) -> Optional[str]:
        return validate_due_date_str(value)

    @field_validator("project_id", "milestone_id", "category", "assignee_id", mode="before")
    @classmethod
    def normalize_optional_refs(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value, 64)


class TaskCreate(TaskBase):
    id: Optional[int | str] = None

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: Optional[int | str]) -> Optional[int | str]:
        if value is None:
            return None
        return validate_task_id_value(value)


class TaskUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")

    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    status: Optional[str] = Field(default=None, max_length=32)
    priority: Optional[str] = Field(default=None, max_length=32)
    due_date: Optional[str] = Field(default=None, max_length=20)
    project_id: Optional[str] = Field(default=None, max_length=64)
    milestone_id: Optional[str] = Field(default=None, max_length=64)
    category: Optional[str] = Field(default=None, max_length=60)
    order: Optional[int] = Field(default=None, ge=0, le=1_000_000)
    assignee_id: Optional[str] = Field(default=None, max_length=64)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Task title cannot be empty.")
        return cleaned

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_task_status(value)

    @field_validator("priority")
    @classmethod
    def validate_priority(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_task_priority(value)

    @field_validator("due_date", mode="before")
    @classmethod
    def validate_due_date(cls, value: Optional[str]) -> Optional[str]:
        return validate_due_date_str(value)

    @field_validator("project_id", "milestone_id", "category", "assignee_id", mode="before")
    @classmethod
    def normalize_optional_refs(cls, value: Optional[str]) -> Optional[str]:
        return _clean_optional_str(value, 64)


class TaskReorderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int | str
    order: int = Field(..., ge=0, le=1_000_000)
    status: Optional[str] = Field(default=None, max_length=32)

    @field_validator("id")
    @classmethod
    def validate_id(cls, value: int | str) -> int | str:
        return validate_task_id_value(value)

    @field_validator("status")
    @classmethod
    def validate_status(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        return normalize_task_status(value)


class TaskReorderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[TaskReorderItem] = Field(..., min_length=1, max_length=500)


class TaskResponse(BaseModel):
    id: int | str
    title: str
    description: Optional[str] = None
    status: str
    priority: str
    due_date: Optional[str] = None
    project_id: Optional[str] = None
    milestone_id: Optional[str] = None
    category: Optional[str] = None
    order: int = 0
    assignee_id: Optional[str] = None
    created_at: Optional[str] = None


class TaskCategoryProgress(BaseModel):
    id: Optional[str] = Field(default=None, alias="_id")
    total: int
    completed: int

    model_config = ConfigDict(populate_by_name=True, serialize_by_alias=True)
