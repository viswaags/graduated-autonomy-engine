from app.schemas.risk_assessment import AutonomyLevel, RiskAssessment
from app.schemas.workflow import WorkflowResponseStatus


def route_autonomy(assessment: RiskAssessment) -> WorkflowResponseStatus:
    if assessment.autonomy_level == AutonomyLevel.AUTONOMOUS:
        return WorkflowResponseStatus.EXECUTED
    if assessment.autonomy_level == AutonomyLevel.CONFIRM:
        return WorkflowResponseStatus.AWAITING_CONFIRMATION
    return WorkflowResponseStatus.PENDING_REVIEW
