import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.models.audit import AuditEventType
from app.schemas.risk_assessment import AutonomyLevel, RiskLevel


class AuditRecord(BaseModel):
    id: uuid.UUID
    action_id: uuid.UUID
    event_type: AuditEventType
    timestamp: datetime
    action_type: str
    target: str
    risk_score: float
    risk_level: RiskLevel
    autonomy_level: AutonomyLevel
    workflow_status: str
    confidence: float | None
    confidence_escalated: bool
    risk_breakdown: dict[str, Any]
    explanation: list[str]
    resolved_properties: dict[str, Any] | None = None

    model_config = ConfigDict(from_attributes=True)
