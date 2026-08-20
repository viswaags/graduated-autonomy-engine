import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.models.audit import AuditEventType
from app.schemas.audit import AuditRecord
from app.schemas.risk_assessment import AutonomyLevel, RiskLevel
from app.services.audit import get_audit_record, list_audit_records


router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=list[AuditRecord])
def list_audit(
    action_id: uuid.UUID | None = None,
    event_type: AuditEventType | None = None,
    autonomy_level: AutonomyLevel | None = None,
    risk_level: RiskLevel | None = None,
    db: Session = Depends(get_db),
) -> list[AuditRecord]:
    return list_audit_records(
        db=db,
        action_id=action_id,
        event_type=event_type,
        autonomy_level=autonomy_level,
        risk_level=risk_level,
    )


@router.get("/{audit_id}", response_model=AuditRecord)
def retrieve_audit_record(
    audit_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> AuditRecord:
    return get_audit_record(audit_id, db)
