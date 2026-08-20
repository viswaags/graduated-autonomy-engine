import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel

from app.schemas.risk_assessment import AutonomyLevel, RiskAssessment, RiskLevel


class WorkflowResponseStatus(str, Enum):
    EXECUTED = "EXECUTED"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    PENDING_REVIEW = "PENDING_REVIEW"
    REJECTED = "REJECTED"


class ActionPreview(BaseModel):
    action: str
    target: str
    description: str
    parameters: dict[str, Any]


class ExecutionResult(BaseModel):
    success: bool
    action_id: uuid.UUID
    message: str
    result: dict[str, Any]


class WorkflowResponse(BaseModel):
    status: WorkflowResponseStatus
    action_id: uuid.UUID
    risk_score: float
    risk_level: RiskLevel
    autonomy_level: AutonomyLevel
    risk_assessment: RiskAssessment
    preview: ActionPreview | None = None
    execution_result: ExecutionResult | None = None
    review_id: uuid.UUID | None = None
    message: str


class ReviewItem(BaseModel):
    review_id: uuid.UUID
    action_id: uuid.UUID
    status: str
    risk_score: float
    risk_level: RiskLevel
    autonomy_level: AutonomyLevel
    preview: ActionPreview
