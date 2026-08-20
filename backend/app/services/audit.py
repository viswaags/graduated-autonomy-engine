import uuid

from fastapi import HTTPException, status
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models.agent_action import AgentActionModel
from app.models.audit import AuditEventType, AuditLogModel
from app.schemas.audit import AuditRecord
from app.schemas.risk_assessment import AutonomyLevel, RiskAssessment, RiskLevel


RISK_WEIGHTS = {
    "reversibility": 0.45,
    "data_scope": 0.40,
    "regulatory": 0.15,
}


def create_audit_event(
    *,
    db: Session,
    action: AgentActionModel,
    assessment: RiskAssessment,
    event_type: AuditEventType,
    workflow_status: str,
    resolved_properties: dict | None = None,
) -> AuditLogModel:
    audit_record = AuditLogModel(
        action_id=action.id,
        event_type=event_type.value,
        action_type=action.action_type,
        target=action.target,
        risk_score=assessment.final_risk,
        risk_level=assessment.risk_level.value,
        autonomy_level=assessment.autonomy_level.value,
        workflow_status=workflow_status,
        confidence=assessment.confidence,
        confidence_escalated=assessment.confidence_escalated,
        risk_breakdown=_risk_breakdown(assessment),
        explanation=_audit_explanation(action, assessment, event_type),
        resolved_properties=resolved_properties,
    )
    db.add(audit_record)
    db.flush()
    return audit_record


def list_audit_records(
    *,
    db: Session,
    action_id: uuid.UUID | None = None,
    event_type: AuditEventType | None = None,
    autonomy_level: AutonomyLevel | None = None,
    risk_level: RiskLevel | None = None,
) -> list[AuditRecord]:
    query: Select[tuple[AuditLogModel]] = select(AuditLogModel)
    if action_id is not None:
        query = query.where(AuditLogModel.action_id == action_id)
    if event_type is not None:
        query = query.where(AuditLogModel.event_type == event_type.value)
    if autonomy_level is not None:
        query = query.where(AuditLogModel.autonomy_level == autonomy_level.value)
    if risk_level is not None:
        query = query.where(AuditLogModel.risk_level == risk_level.value)

    records = db.scalars(query.order_by(AuditLogModel.timestamp, AuditLogModel.id)).all()
    return [AuditRecord.model_validate(record) for record in records]


def get_audit_record(audit_id: uuid.UUID, db: Session) -> AuditRecord:
    audit_record = db.get(AuditLogModel, audit_id)
    if audit_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Audit record not found.",
        )
    return AuditRecord.model_validate(audit_record)


def _risk_breakdown(assessment: RiskAssessment) -> dict:
    dimensions = {
        "reversibility": assessment.dimension_scores.reversibility,
        "data_scope": assessment.dimension_scores.data_scope,
        "regulatory": assessment.dimension_scores.regulatory,
    }

    breakdown = {
        name: {
            "score": score,
            "weight": RISK_WEIGHTS[name],
            "contribution": round(score * RISK_WEIGHTS[name], 2),
        }
        for name, score in dimensions.items()
    }
    breakdown.update(
        {
            "base_risk": assessment.base_risk,
            "final_risk": assessment.final_risk,
            "confidence": assessment.confidence,
            "confidence_escalated": assessment.confidence_escalated,
            "autonomy_level": assessment.autonomy_level.value,
            "risk_level": assessment.risk_level.value,
        }
    )
    return breakdown


def _audit_explanation(
    action: AgentActionModel,
    assessment: RiskAssessment,
    event_type: AuditEventType,
) -> list[str]:
    explanations = [_threshold_explanation(assessment)]

    if assessment.confidence_escalated:
        if assessment.confidence is None:
            explanations.append(
                "Missing confidence triggered a one-level autonomy escalation."
            )
        else:
            explanations.append(
                f"Confidence {assessment.confidence:.2f} triggered a one-level autonomy escalation."
            )

    category = _regulatory_floor_category(action)
    if category is not None:
        explanations.append(f"{category} actions cannot be routed autonomously.")

    explanations.append(f"Audit event recorded: {event_type.value}.")
    return explanations


def _threshold_explanation(assessment: RiskAssessment) -> str:
    if assessment.final_risk < 2.50:
        return (
            f"Risk score {assessment.final_risk:.2f} falls below the autonomous threshold."
        )
    if assessment.final_risk < 6.50:
        return (
            f"Risk score {assessment.final_risk:.2f} falls within the confirmation range."
        )
    return f"Risk score {assessment.final_risk:.2f} exceeds the full-review threshold."


def _regulatory_floor_category(action: AgentActionModel) -> str | None:
    category = action.parameters.get("regulatory_category")
    if not isinstance(category, str):
        return None

    normalized_category = category.strip().upper()
    if normalized_category == "HEALTHCARE":
        return "Healthcare"
    if normalized_category == "LEGAL":
        return "Legal"
    return None
