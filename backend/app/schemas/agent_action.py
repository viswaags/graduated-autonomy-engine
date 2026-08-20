import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ActionType(str, Enum):
    READ = "READ"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    BULK_DELETE = "BULK_DELETE"


class AgentActionBase(BaseModel):
    action_type: ActionType
    description: str = Field(min_length=1)
    target: str = Field(min_length=1)
    parameters: dict[str, Any]
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @field_validator("description", "target")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        normalized_value = value.strip()
        if not normalized_value:
            raise ValueError("Field must not be empty")
        return normalized_value


class AgentActionCreate(AgentActionBase):
    pass


class AgentAction(AgentActionBase):
    id: uuid.UUID
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AgentRunRequest(BaseModel):
    message: str = Field(min_length=1)
