import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.agent_action import AgentActionModel
from app.models.audit import AuditEventType
from app.models.workflow import ConfirmationRequestModel, ReviewItemModel, WorkflowStatus
from app.schemas.agent_action import AgentActionCreate
from app.schemas.risk_assessment import AutonomyLevel, RiskAssessment
from app.schemas.resolved_action import ResolvedAction
from app.schemas.workflow import (
    ActionPreview,
    ExecutionResult,
    ReviewItem,
    WorkflowResponse,
    WorkflowResponseStatus,
)
from app.services import audit as audit_service
from app.services.action_property_resolver import resolve_action_properties
from app.services.autonomy_router import route_autonomy
from app.services.risk_scorer import assess_risk
from app.tools.demo_executor import DemoActionExecutor


executor = DemoActionExecutor()
ALLOWED_STATUS_TRANSITIONS = {
    WorkflowStatus.PENDING.value: {
        WorkflowStatus.APPROVED.value,
        WorkflowStatus.REJECTED.value,
    },
    WorkflowStatus.APPROVED.value: {WorkflowStatus.EXECUTED.value},
    WorkflowStatus.REJECTED.value: set(),
    WorkflowStatus.EXECUTED.value: set(),
}


def execute_governed_action(action: AgentActionCreate, db: Session) -> WorkflowResponse:
    resolved = resolve_action_properties(action, db)
    resolved_action = _resolved_to_action_create(resolved)
    assessment = assess_risk(resolved_action)
    action_model = _store_action(action, db)
    workflow_status = route_autonomy(assessment)
    resolved_props = resolved.resolved_properties.model_dump(mode="json")
    audit_service.create_audit_event(
        db=db,
        action=action_model,
        assessment=assessment,
        event_type=AuditEventType.ACTION_ASSESSED,
        workflow_status=workflow_status.value,
        resolved_properties=resolved_props,
    )

    if workflow_status == WorkflowResponseStatus.EXECUTED:
        execution_result = executor.execute(action_id=action_model.id, action=action, db=db)
        audit_service.create_audit_event(
            db=db,
            action=action_model,
            assessment=assessment,
            event_type=AuditEventType.ACTION_EXECUTED,
            workflow_status=WorkflowResponseStatus.EXECUTED.value,
        )
        db.commit()
        return _workflow_response(
            status=WorkflowResponseStatus.EXECUTED,
            action_id=action_model.id,
            assessment=assessment,
            execution_result=execution_result,
            message="Action executed after autonomous approval.",
        )

    if workflow_status == WorkflowResponseStatus.AWAITING_CONFIRMATION:
        confirmation = ConfirmationRequestModel(
            action_id=action_model.id,
            risk_score=assessment.final_risk,
            risk_level=assessment.risk_level.value,
            autonomy_level=assessment.autonomy_level.value,
            assessment=assessment.model_dump(mode="json"),
        )
        db.add(confirmation)
        audit_service.create_audit_event(
            db=db,
            action=action_model,
            assessment=assessment,
            event_type=AuditEventType.CONFIRMATION_REQUIRED,
            workflow_status=WorkflowResponseStatus.AWAITING_CONFIRMATION.value,
        )
        db.commit()
        return _workflow_response(
            status=WorkflowResponseStatus.AWAITING_CONFIRMATION,
            action_id=action_model.id,
            assessment=assessment,
            preview=_preview(action),
            message="Action is awaiting confirmation and has not been executed.",
        )

    review = ReviewItemModel(
        action_id=action_model.id,
        risk_score=assessment.final_risk,
        risk_level=assessment.risk_level.value,
        autonomy_level=assessment.autonomy_level.value,
        assessment=assessment.model_dump(mode="json"),
    )
    db.add(review)
    audit_service.create_audit_event(
        db=db,
        action=action_model,
        assessment=assessment,
        event_type=AuditEventType.REVIEW_REQUIRED,
        workflow_status=WorkflowResponseStatus.PENDING_REVIEW.value,
    )
    db.commit()
    return _workflow_response(
        status=WorkflowResponseStatus.PENDING_REVIEW,
        action_id=action_model.id,
        assessment=assessment,
        preview=_preview(action),
        review_id=review.id,
        message="Action requires full review and has not been executed.",
    )


def confirm_action(action_id: uuid.UUID, db: Session) -> WorkflowResponse:
    confirmation = db.scalar(
        select(ConfirmationRequestModel).where(
            ConfirmationRequestModel.action_id == action_id
        )
    )
    if confirmation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmation request not found.",
        )
    if confirmation.status != WorkflowStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Confirmation request is already {confirmation.status}.",
        )

    _transition_status(confirmation, WorkflowStatus.APPROVED)
    assessment = RiskAssessment.model_validate(confirmation.assessment)
    audit_service.create_audit_event(
        db=db,
        action=confirmation.action,
        assessment=assessment,
        event_type=AuditEventType.CONFIRMATION_APPROVED,
        workflow_status=WorkflowStatus.APPROVED.value,
    )
    db.flush()
    action = _action_schema_from_model(confirmation.action)
    execution_result = executor.execute(action_id=confirmation.action_id, action=action, db=db)
    _transition_status(confirmation, WorkflowStatus.EXECUTED)
    confirmation.execution_result = execution_result.model_dump(mode="json")
    audit_service.create_audit_event(
        db=db,
        action=confirmation.action,
        assessment=assessment,
        event_type=AuditEventType.ACTION_EXECUTED,
        workflow_status=WorkflowStatus.EXECUTED.value,
    )
    db.commit()

    return _workflow_response(
        status=WorkflowResponseStatus.EXECUTED,
        action_id=confirmation.action_id,
        assessment=assessment,
        execution_result=execution_result,
        message="Confirmed action executed successfully.",
    )


def reject_action(action_id: uuid.UUID, db: Session) -> WorkflowResponse:
    confirmation = db.scalar(
        select(ConfirmationRequestModel).where(
            ConfirmationRequestModel.action_id == action_id
        )
    )
    if confirmation is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Confirmation request not found.",
        )
    if confirmation.status != WorkflowStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Confirmation request is already {confirmation.status}.",
        )

    _transition_status(confirmation, WorkflowStatus.REJECTED)
    assessment = RiskAssessment.model_validate(confirmation.assessment)
    audit_service.create_audit_event(
        db=db,
        action=confirmation.action,
        assessment=assessment,
        event_type=AuditEventType.CONFIRMATION_REJECTED,
        workflow_status=WorkflowStatus.REJECTED.value,
    )
    db.commit()

    return _workflow_response(
        status=WorkflowResponseStatus.REJECTED,
        action_id=confirmation.action_id,
        assessment=assessment,
        preview=_preview(_action_schema_from_model(confirmation.action)),
        message="Confirmation request rejected. Action was not executed.",
    )


def list_reviews(db: Session) -> list[ReviewItem]:
    reviews = db.scalars(select(ReviewItemModel).order_by(ReviewItemModel.created_at)).all()
    return [
        ReviewItem(
            review_id=review.id,
            action_id=review.action_id,
            status=review.status,
            risk_score=review.risk_score,
            risk_level=review.risk_level,
            autonomy_level=review.autonomy_level,
            preview=_preview(_action_schema_from_model(review.action)),
        )
        for review in reviews
    ]


def approve_review(review_id: uuid.UUID, db: Session) -> WorkflowResponse:
    review = db.get(ReviewItemModel, review_id)
    if review is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review item not found.",
        )
    if review.status != WorkflowStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Review item is already {review.status}.",
        )

    _transition_status(review, WorkflowStatus.APPROVED)
    assessment = RiskAssessment.model_validate(review.assessment)
    audit_service.create_audit_event(
        db=db,
        action=review.action,
        assessment=assessment,
        event_type=AuditEventType.REVIEW_APPROVED,
        workflow_status=WorkflowStatus.APPROVED.value,
    )
    db.flush()
    action = _action_schema_from_model(review.action)
    execution_result = executor.execute(action_id=review.action_id, action=action, db=db)
    _transition_status(review, WorkflowStatus.EXECUTED)
    review.execution_result = execution_result.model_dump(mode="json")
    audit_service.create_audit_event(
        db=db,
        action=review.action,
        assessment=assessment,
        event_type=AuditEventType.ACTION_EXECUTED,
        workflow_status=WorkflowStatus.EXECUTED.value,
    )
    db.commit()

    return _workflow_response(
        status=WorkflowResponseStatus.EXECUTED,
        action_id=review.action_id,
        assessment=assessment,
        execution_result=execution_result,
        review_id=review.id,
        message="Reviewed action approved and executed successfully.",
    )


def reject_review(review_id: uuid.UUID, db: Session) -> WorkflowResponse:
    review = db.get(ReviewItemModel, review_id)
    if review is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Review item not found.",
        )
    if review.status != WorkflowStatus.PENDING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Review item is already {review.status}.",
        )

    _transition_status(review, WorkflowStatus.REJECTED)
    assessment = RiskAssessment.model_validate(review.assessment)
    audit_service.create_audit_event(
        db=db,
        action=review.action,
        assessment=assessment,
        event_type=AuditEventType.REVIEW_REJECTED,
        workflow_status=WorkflowStatus.REJECTED.value,
    )
    db.commit()

    return _workflow_response(
        status=WorkflowResponseStatus.REJECTED,
        action_id=review.action_id,
        assessment=assessment,
        preview=_preview(_action_schema_from_model(review.action)),
        review_id=review.id,
        message="Review item rejected. Action was not executed.",
    )


def _store_action(action: AgentActionCreate, db: Session) -> AgentActionModel:
    action_model = AgentActionModel(
        action_type=action.action_type.value,
        description=action.description,
        target=action.target,
        parameters=action.parameters,
        confidence=action.confidence if action.confidence is not None else 0.0,
    )
    db.add(action_model)
    db.flush()
    return action_model


def _workflow_response(
    *,
    status: WorkflowResponseStatus,
    action_id: uuid.UUID,
    assessment: RiskAssessment,
    message: str,
    preview: ActionPreview | None = None,
    execution_result: ExecutionResult | None = None,
    review_id: uuid.UUID | None = None,
) -> WorkflowResponse:
    return WorkflowResponse(
        status=status,
        action_id=action_id,
        risk_score=assessment.final_risk,
        risk_level=assessment.risk_level,
        autonomy_level=assessment.autonomy_level,
        risk_assessment=assessment,
        preview=preview,
        execution_result=execution_result,
        review_id=review_id,
        message=message,
    )


def _preview(action: AgentActionCreate) -> ActionPreview:
    return ActionPreview(
        action=action.action_type.value,
        target=action.target,
        description=action.description,
        parameters=action.parameters,
    )


def _action_schema_from_model(action: AgentActionModel) -> AgentActionCreate:
    return AgentActionCreate(
        action_type=action.action_type,
        description=action.description,
        target=action.target,
        parameters=action.parameters,
        confidence=action.confidence,
    )


def _resolved_to_action_create(resolved: ResolvedAction) -> AgentActionCreate:
    return AgentActionCreate(
        action_type=resolved.action_type,
        description=resolved.description,
        target=resolved.target,
        parameters=resolved.parameters,
        confidence=resolved.confidence,
    )


def _transition_status(
    workflow_item: ConfirmationRequestModel | ReviewItemModel,
    next_status: WorkflowStatus,
) -> None:
    allowed_next_statuses = ALLOWED_STATUS_TRANSITIONS[workflow_item.status]
    if next_status.value not in allowed_next_statuses:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Cannot transition workflow item from "
                f"{workflow_item.status} to {next_status.value}."
            ),
        )

    workflow_item.status = next_status.value
