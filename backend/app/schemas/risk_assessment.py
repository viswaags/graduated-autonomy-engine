from enum import Enum

from pydantic import BaseModel, Field


class AutonomyLevel(str, Enum):
    AUTONOMOUS = "AUTONOMOUS"
    CONFIRM = "CONFIRM"
    FULL_REVIEW = "FULL_REVIEW"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class RegulatoryCategory(str, Enum):
    GENERAL = "GENERAL"
    INTERNAL = "INTERNAL"
    FINANCIAL = "FINANCIAL"
    PII = "PII"
    HEALTHCARE = "HEALTHCARE"
    LEGAL = "LEGAL"
    UNKNOWN = "UNKNOWN"


class DimensionScores(BaseModel):
    reversibility: float = Field(ge=0.0, le=10.0)
    data_scope: float = Field(ge=0.0, le=10.0)
    regulatory: float = Field(ge=0.0, le=10.0)


class RiskAssessment(BaseModel):
    base_risk: float = Field(ge=0.0, le=10.0)
    final_risk: float = Field(ge=0.0, le=10.0)
    risk_level: RiskLevel
    autonomy_level: AutonomyLevel
    dimension_scores: DimensionScores
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    confidence_escalated: bool
    explanation: list[str]
