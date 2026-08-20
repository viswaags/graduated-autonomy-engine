from typing import Any

from pydantic import BaseModel, Field

from app.schemas.agent_action import ActionType


class ResolvedProperties(BaseModel):
    original_record_count: int | None = None
    resolved_record_count: int | None = None
    original_regulatory_category: str | None = None
    resolved_regulatory_category: str | None = None
    resolution_source: str = "gemini"
    record_count_resolved: bool = False
    regulatory_category_resolved: bool = False


class ResolvedAction(BaseModel):
    action_type: ActionType
    description: str
    target: str
    parameters: dict[str, Any]
    confidence: float | None = None
    original_parameters: dict[str, Any] = Field(default_factory=dict)
    resolved_properties: ResolvedProperties = Field(default_factory=ResolvedProperties)
