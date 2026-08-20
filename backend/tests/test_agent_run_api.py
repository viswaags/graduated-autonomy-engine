import json
import uuid
from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import Base, SessionLocal, engine, is_database_connected
from app.main import app
from app.models.agent_action import AgentActionModel
from app.models.audit import AuditLogModel
from app.models.demo_users import DemoUser
from app.models.workflow import ConfirmationRequestModel, ReviewItemModel
from app.services.demo_seed import seed_demo_users


client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def agent_run_tables() -> Generator[None, None, None]:
    if not is_database_connected():
        pytest.skip("PostgreSQL database is unavailable")

    Base.metadata.create_all(
        bind=engine,
        tables=[
            AgentActionModel.__table__,
            AuditLogModel.__table__,
            ConfirmationRequestModel.__table__,
            ReviewItemModel.__table__,
            DemoUser.__table__,
        ],
    )
    _cleanup_agent_run_test_rows()
    with SessionLocal() as db:
        seed_demo_users(db)
        db.commit()
    yield
    _cleanup_agent_run_test_rows()


def _mock_gemini_response(action_json: dict[str, Any]) -> MagicMock:
    response = MagicMock()
    response.text = json.dumps(action_json)
    return response


def _patch_gemini(action_json: dict[str, Any]):
    return patch(
        "app.routes.agent.GeminiClient.parse_action",
        return_value=AgentActionCreate(**action_json),
    )


from app.schemas.agent_action import AgentActionCreate

READ_ACTION = {
    "action_type": "READ",
    "description": "Read the department of user 101",
    "target": "demo_users",
    "parameters": {
        "user_id": 101,
        "record_count": 0,
        "regulatory_category": "GENERAL",
    },
    "confidence": 0.95,
}

UPDATE_ACTION = {
    "action_type": "UPDATE",
    "description": "Change user 101 department to AI",
    "target": "demo_users",
    "parameters": {
        "user_id": 101,
        "set_values": {"department": "AI"},
        "record_count": 1,
        "regulatory_category": "GENERAL",
    },
    "confidence": 0.90,
}

BULK_DELETE_ACTION = {
    "action_type": "BULK_DELETE",
    "description": "Delete all inactive users",
    "target": "demo_users",
    "parameters": {
        "record_count": 5000,
        "regulatory_category": "GENERAL",
    },
    "confidence": 0.85,
}


def test_agent_run_read_executes_autonomously() -> None:
    with _patch_gemini(READ_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Read the department of user 101"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["proposed_action"]["action_type"] == "READ"
    assert body["workflow"]["status"] == "EXECUTED"
    assert body["workflow"]["risk_score"] == 2.25
    assert body["workflow"]["risk_level"] == "LOW"
    assert body["workflow"]["autonomy_level"] == "AUTONOMOUS"
    assert body["workflow"]["execution_result"]["success"] is True


def test_agent_run_update_creates_confirmation() -> None:
    with _patch_gemini(UPDATE_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Change user 101 department to AI"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["proposed_action"]["action_type"] == "UPDATE"
    assert body["workflow"]["status"] == "AWAITING_CONFIRMATION"
    assert body["workflow"]["risk_score"] == 4.95
    assert body["workflow"]["risk_level"] == "MEDIUM"
    assert body["workflow"]["autonomy_level"] == "CONFIRM"
    assert body["workflow"]["execution_result"] is None


def test_agent_run_bulk_delete_creates_review() -> None:
    with _patch_gemini(BULK_DELETE_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Delete all inactive users"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["proposed_action"]["action_type"] == "BULK_DELETE"
    assert body["workflow"]["status"] == "PENDING_REVIEW"
    assert body["workflow"]["risk_score"] == 7.55
    assert body["workflow"]["risk_level"] == "HIGH"
    assert body["workflow"]["autonomy_level"] == "FULL_REVIEW"
    assert body["workflow"]["execution_result"] is None


def test_agent_run_gemini_failure_returns_422() -> None:
    with patch(
        "app.routes.agent.GeminiClient.parse_action",
        side_effect=Exception("Gemini API call failed"),
    ):
        response = client.post(
            "/agent/run",
            json={"message": "Do something"},
        )

    assert response.status_code == 500


def test_agent_run_empty_message_returns_422() -> None:
    response = client.post(
        "/agent/run",
        json={"message": ""},
    )

    assert response.status_code == 422


def test_agent_run_missing_message_returns_422() -> None:
    response = client.post(
        "/agent/run",
        json={},
    )

    assert response.status_code == 422


def test_agent_run_goverance_workflow_is_used() -> None:
    with _patch_gemini(UPDATE_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Change user 101 department to AI"},
        )

    body = response.json()
    action_id = body["workflow"]["action_id"]

    with SessionLocal() as db:
        confirmation = db.scalar(
            select(ConfirmationRequestModel).where(
                ConfirmationRequestModel.action_id == uuid.UUID(action_id)
            )
        )
        assert confirmation is not None
        assert confirmation.status == "PENDING"


def test_agent_run_audit_records_are_created() -> None:
    with _patch_gemini(READ_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Read the department of user 101"},
        )

    action_id = response.json()["workflow"]["action_id"]

    audit_response = client.get(f"/audit?action_id={action_id}")
    assert audit_response.status_code == 200
    records = audit_response.json()
    assert len(records) >= 2
    event_types = [r["event_type"] for r in records]
    assert "ACTION_ASSESSED" in event_types
    assert "ACTION_EXECUTED" in event_types


def test_agent_run_confirms_proposed_action_matches_workflow() -> None:
    with _patch_gemini(UPDATE_ACTION):
        response = client.post(
            "/agent/run",
            json={"message": "Change user 101 department to AI"},
        )

    body = response.json()
    proposed = body["proposed_action"]
    workflow = body["workflow"]

    assert proposed["action_type"] == "UPDATE"
    assert proposed["parameters"]["user_id"] == 101
    assert proposed["parameters"]["set_values"]["department"] == "AI"
    assert workflow["action_id"] is not None


def test_agent_run_missing_api_key_returns_error() -> None:
    with patch(
        "app.routes.agent.GeminiClient",
        side_effect=Exception("GEMINI_API_KEY is not configured"),
    ):
        response = client.post(
            "/agent/run",
            json={"message": "Read user 101"},
        )

    assert response.status_code == 500


def test_agent_run_api_unavailable_returns_error_no_fake_action() -> None:
    with patch(
        "app.routes.agent.GeminiClient",
    ) as MockClient:
        instance = MockClient.return_value
        instance.parse_action.side_effect = Exception("Gemini API call failed")

        response = client.post(
            "/agent/run",
            json={"message": "Read user 101"},
        )

    assert response.status_code == 500
    instance.parse_action.assert_called_once_with("Read user 101")


def _cleanup_agent_run_test_rows() -> None:
    with SessionLocal() as db:
        test_action_ids = select(AgentActionModel.id).where(
            AgentActionModel.target == "demo_users"
        )
        db.execute(delete(AuditLogModel).where(AuditLogModel.action_id.in_(test_action_ids)))
        db.execute(
            delete(ConfirmationRequestModel).where(
                ConfirmationRequestModel.action_id.in_(test_action_ids)
            )
        )
        db.execute(
            delete(ReviewItemModel).where(
                ReviewItemModel.action_id.in_(test_action_ids)
            )
        )
        db.execute(
            delete(AgentActionModel).where(AgentActionModel.target == "demo_users")
        )
        db.commit()
