import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import Base, SessionLocal, engine, is_database_connected
from app.main import app
from app.models.agent_action import AgentActionModel
from app.models.audit import AuditLogModel
from app.models.demo_users import DemoUser
from app.models.workflow import ConfirmationRequestModel, ReviewItemModel, WorkflowStatus
from app.services.demo_seed import seed_demo_users


client = TestClient(app)


@pytest.fixture(autouse=True)
def workflow_tables() -> Generator[None, None, None]:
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
    _cleanup_test_workflows()
    with SessionLocal() as db:
        seed_demo_users(db)
        db.commit()
    yield
    _cleanup_test_workflows()


def read_payload() -> dict:
    return {
        "action_type": "READ",
        "description": "Read user information",
        "target": "demo_users",
        "parameters": {
            "user_id": 101,
            "record_count": 0,
            "regulatory_category": "GENERAL",
        },
        "confidence": 0.95,
    }


def update_payload() -> dict:
    return {
        "action_type": "UPDATE",
        "description": "Update user 101 department",
        "target": "demo_users",
        "parameters": {
            "user_id": 101,
            "set_values": {"department": "AI"},
            "record_count": 1,
            "regulatory_category": "GENERAL",
        },
        "confidence": 0.90,
    }


def bulk_delete_payload() -> dict:
    return {
        "action_type": "BULK_DELETE",
        "description": "Delete 10000 inactive users",
        "target": "demo_users",
        "parameters": {
            "record_count": 10000,
            "regulatory_category": "GENERAL",
        },
        "confidence": 0.99,
    }


def test_read_action_executes_autonomously() -> None:
    response = client.post("/actions/execute", json=read_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "EXECUTED"
    assert body["risk_score"] == 2.25
    assert body["risk_level"] == "LOW"
    assert body["autonomy_level"] == "AUTONOMOUS"
    assert body["execution_result"]["success"] is True
    assert body["execution_result"]["result"]["operation"] == "READ"


def test_update_action_creates_confirmation_without_execution() -> None:
    response = client.post("/actions/execute", json=update_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "AWAITING_CONFIRMATION"
    assert body["risk_score"] == 4.95
    assert body["risk_level"] == "MEDIUM"
    assert body["autonomy_level"] == "CONFIRM"
    assert body["preview"]["action"] == "UPDATE"
    assert body["execution_result"] is None


def test_confirmation_approval_executes_action_once() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    approved = client.post(f"/actions/{action_id}/confirm")
    duplicate = client.post(f"/actions/{action_id}/confirm")

    assert approved.status_code == 200
    assert approved.json()["status"] == "EXECUTED"
    assert approved.json()["execution_result"]["result"]["operation"] == "UPDATE"
    assert duplicate.status_code == 409

    with SessionLocal() as db:
        confirmation = db.scalar(
            select(ConfirmationRequestModel).where(
                ConfirmationRequestModel.action_id == uuid.UUID(action_id)
            )
        )
        assert confirmation is not None
        assert confirmation.status == WorkflowStatus.EXECUTED.value


def test_executed_confirmation_cannot_be_rejected() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    approved = client.post(f"/actions/{action_id}/confirm")
    rejected_after_execution = client.post(f"/actions/{action_id}/reject")

    assert approved.status_code == 200
    assert approved.json()["status"] == "EXECUTED"
    assert rejected_after_execution.status_code == 409


def test_confirmation_rejection_does_not_execute_action() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    rejected = client.post(f"/actions/{action_id}/reject")
    approved_after_rejection = client.post(f"/actions/{action_id}/confirm")

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["execution_result"] is None
    assert approved_after_rejection.status_code == 409


def test_bulk_delete_creates_review_without_execution() -> None:
    response = client.post("/actions/execute", json=bulk_delete_payload())

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "PENDING_REVIEW"
    assert body["risk_score"] == 7.55
    assert body["risk_level"] == "HIGH"
    assert body["autonomy_level"] == "FULL_REVIEW"
    assert body["review_id"] is not None
    assert body["execution_result"] is None


def test_review_approval_executes_action_once() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()
    review_id = pending["review_id"]

    approved = client.post(f"/reviews/{review_id}/approve")
    duplicate = client.post(f"/reviews/{review_id}/approve")

    assert approved.status_code == 200
    assert approved.json()["status"] == "EXECUTED"
    assert approved.json()["execution_result"]["result"]["operation"] == "BULK_DELETE"
    assert duplicate.status_code == 409


def test_executed_review_cannot_be_rejected() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()
    review_id = pending["review_id"]

    approved = client.post(f"/reviews/{review_id}/approve")
    rejected_after_execution = client.post(f"/reviews/{review_id}/reject")

    assert approved.status_code == 200
    assert approved.json()["status"] == "EXECUTED"
    assert rejected_after_execution.status_code == 409


def test_review_rejection_does_not_execute_action() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()
    review_id = pending["review_id"]

    rejected = client.post(f"/reviews/{review_id}/reject")
    approved_after_rejection = client.post(f"/reviews/{review_id}/approve")

    assert rejected.status_code == 200
    assert rejected.json()["status"] == "REJECTED"
    assert rejected.json()["execution_result"] is None
    assert approved_after_rejection.status_code == 409


def test_reviews_endpoint_lists_pending_review_items() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()

    response = client.get("/reviews")

    assert response.status_code == 200
    assert any(item["review_id"] == pending["review_id"] for item in response.json())


def test_full_review_action_cannot_execute_before_approval() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()

    assert pending["status"] == "PENDING_REVIEW"
    assert pending["execution_result"] is None

    with SessionLocal() as db:
        review = db.get(ReviewItemModel, uuid.UUID(pending["review_id"]))
        assert review is not None
        assert review.execution_result is None
        assert review.status == WorkflowStatus.PENDING.value


def test_executor_is_not_exposed_through_public_api() -> None:
    response = client.post("/tools/demo-executor", json=read_payload())

    assert response.status_code == 404


def test_invalid_confirmation_action_id_fails_safely() -> None:
    response = client.post(f"/actions/{uuid.uuid4()}/confirm")

    assert response.status_code == 404


def test_invalid_review_id_fails_safely() -> None:
    response = client.post(f"/reviews/{uuid.uuid4()}/approve")

    assert response.status_code == 404


def _cleanup_test_workflows() -> None:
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
        db.execute(delete(AgentActionModel).where(AgentActionModel.target == "demo_users"))
        db.commit()
