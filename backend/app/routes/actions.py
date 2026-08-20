import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.agent_action import AgentActionCreate
from app.schemas.risk_assessment import RiskAssessment
from app.schemas.workflow import WorkflowResponse
from app.services.risk_scorer import assess_risk
from app.services.workflow import confirm_action, execute_governed_action, reject_action


router = APIRouter(prefix="/actions", tags=["actions"])


@router.post("/assess", response_model=RiskAssessment)
def assess_action(action: AgentActionCreate) -> RiskAssessment:
    return assess_risk(action)


@router.post("/execute", response_model=WorkflowResponse)
def execute_action(
    action: AgentActionCreate,
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    return execute_governed_action(action, db)


@router.post("/{action_id}/confirm", response_model=WorkflowResponse)
def confirm_pending_action(
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    return confirm_action(action_id, db)


@router.post("/{action_id}/reject", response_model=WorkflowResponse)
def reject_pending_action(
    action_id: uuid.UUID,
    db: Session = Depends(get_db),
) -> WorkflowResponse:
    return reject_action(action_id, db)
