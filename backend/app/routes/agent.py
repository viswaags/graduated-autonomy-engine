from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db import get_db
from app.schemas.agent_action import AgentActionCreate, AgentRunRequest
from app.schemas.resolved_action import ResolvedAction
from app.schemas.workflow import WorkflowResponse
from app.services.action_property_resolver import resolve_action_properties
from app.services.gemini_client import GeminiClient, GeminiClientError
from app.services.workflow import execute_governed_action


router = APIRouter(prefix="/agent", tags=["agent"])


class AgentRunResponse(BaseModel):
    proposed_action: AgentActionCreate
    resolved_action: ResolvedAction
    workflow: WorkflowResponse


@router.post("/run", response_model=AgentRunResponse)
def agent_run(
    request: AgentRunRequest,
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    try:
        client = GeminiClient()
        action = client.parse_action(request.message)
    except GeminiClientError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        )

    resolved = resolve_action_properties(action, db)
    workflow = execute_governed_action(action, db)

    return AgentRunResponse(
        proposed_action=action,
        resolved_action=resolved,
        workflow=workflow,
    )
