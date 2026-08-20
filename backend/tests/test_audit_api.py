import uuid
from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db import Base, SessionLocal, engine, is_database_connected
from app.main import app
from app.models.agent_action import AgentActionModel
from app.models.audit import AuditEventType, AuditLogModel
from app.models.demo_users import DemoUser
from app.models.workflow import ConfirmationRequestModel, ReviewItemModel
from app.services import workflow
from app.services.demo_seed import seed_demo_users


client = TestClient(app)


@pytest.fixture(autouse=True)
def audit_tables() -> Generator[None, None, None]:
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
    _cleanup_audit_test_rows()
    with SessionLocal() as db:
        seed_demo_users(db)
        db.commit()
    yield
    _cleanup_audit_test_rows()


def read_payload(confidence: float | None = 0.95) -> dict:
    payload = {
        "action_type": "READ",
        "description": "Read user information",
        "target": "demo_users",
        "parameters": {
            "user_id": 101,
            "record_count": 0,
            "regulatory_category": "GENERAL",
        },
    }
    if confidence is not None:
        payload["confidence"] = confidence
    return payload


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


def test_initial_governance_decision_creates_action_assessed() -> None:
    response = client.post("/actions/execute", json=update_payload())
    action_id = response.json()["action_id"]

    events = _audit_events(action_id)

    assert events[0] == AuditEventType.ACTION_ASSESSED.value


def test_autonomous_action_creates_expected_audit_events() -> None:
    response = client.post("/actions/execute", json=read_payload())
    action_id = response.json()["action_id"]

    assert response.json()["status"] == "EXECUTED"
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.ACTION_EXECUTED.value,
    ]


def test_confirm_action_creates_required_audit_events() -> None:
    response = client.post("/actions/execute", json=update_payload())
    action_id = response.json()["action_id"]

    assert response.json()["status"] == "AWAITING_CONFIRMATION"
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.CONFIRMATION_REQUIRED.value,
    ]


def test_confirming_creates_approval_and_execution_audit_events() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    response = client.post(f"/actions/{action_id}/confirm")

    assert response.status_code == 200
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.CONFIRMATION_REQUIRED.value,
        AuditEventType.CONFIRMATION_APPROVED.value,
        AuditEventType.ACTION_EXECUTED.value,
    ]


def test_rejecting_confirmation_creates_rejection_audit_event() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    response = client.post(f"/actions/{action_id}/reject")

    assert response.status_code == 200
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.CONFIRMATION_REQUIRED.value,
        AuditEventType.CONFIRMATION_REJECTED.value,
    ]


def test_full_review_creates_required_audit_events() -> None:
    response = client.post("/actions/execute", json=bulk_delete_payload())
    action_id = response.json()["action_id"]

    assert response.json()["status"] == "PENDING_REVIEW"
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.REVIEW_REQUIRED.value,
    ]


def test_review_approval_creates_approval_and_execution_audit_events() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()
    action_id = pending["action_id"]

    response = client.post(f"/reviews/{pending['review_id']}/approve")

    assert response.status_code == 200
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.REVIEW_REQUIRED.value,
        AuditEventType.REVIEW_APPROVED.value,
        AuditEventType.ACTION_EXECUTED.value,
    ]


def test_review_rejection_creates_rejection_audit_event() -> None:
    pending = client.post("/actions/execute", json=bulk_delete_payload()).json()
    action_id = pending["action_id"]

    response = client.post(f"/reviews/{pending['review_id']}/reject")

    assert response.status_code == 200
    assert _audit_events(action_id) == [
        AuditEventType.ACTION_ASSESSED.value,
        AuditEventType.REVIEW_REQUIRED.value,
        AuditEventType.REVIEW_REJECTED.value,
    ]


def test_risk_breakdown_is_stored_correctly() -> None:
    action_id = client.post("/actions/execute", json=update_payload()).json()["action_id"]

    audit_record = _first_audit_record(action_id)
    breakdown = audit_record["risk_breakdown"]

    assert breakdown["reversibility"] == {
        "score": 6.0,
        "weight": 0.45,
        "contribution": 2.7,
    }
    assert breakdown["data_scope"] == {
        "score": 3.0,
        "weight": 0.4,
        "contribution": 1.2,
    }
    assert breakdown["regulatory"] == {
        "score": 7.0,
        "weight": 0.15,
        "contribution": 1.05,
    }


def test_base_and_final_risk_are_stored_correctly() -> None:
    action_id = client.post("/actions/execute", json=update_payload()).json()["action_id"]

    audit_record = _first_audit_record(action_id)

    assert audit_record["risk_score"] == 4.95
    assert audit_record["risk_breakdown"]["base_risk"] == 4.95
    assert audit_record["risk_breakdown"]["final_risk"] == 4.95


def test_confidence_and_confidence_escalation_are_stored_correctly() -> None:
    action_id = client.post("/actions/execute", json=read_payload(confidence=0.55)).json()[
        "action_id"
    ]

    audit_record = _first_audit_record(action_id)

    assert audit_record["confidence"] == 0.55
    assert audit_record["confidence_escalated"] is True
    assert audit_record["risk_breakdown"]["confidence"] == 0.55
    assert audit_record["risk_breakdown"]["confidence_escalated"] is True


def test_human_readable_explanation_is_present() -> None:
    action_id = client.post("/actions/execute", json=update_payload()).json()["action_id"]

    audit_record = _first_audit_record(action_id)

    assert audit_record["explanation"]
    assert "Risk score 4.95 falls within the confirmation range." in audit_record[
        "explanation"
    ]


def test_audit_records_remain_after_workflow_completes() -> None:
    pending = client.post("/actions/execute", json=update_payload()).json()
    action_id = pending["action_id"]

    client.post(f"/actions/{action_id}/confirm")

    response = client.get(f"/audit?action_id={action_id}")
    assert response.status_code == 200
    assert len(response.json()) == 4


def test_audit_record_can_be_retrieved_by_id() -> None:
    action_id = client.post("/actions/execute", json=read_payload()).json()["action_id"]
    audit_record = _first_audit_record(action_id)

    response = client.get(f"/audit/{audit_record['id']}")

    assert response.status_code == 200
    assert response.json()["id"] == audit_record["id"]


def test_audit_api_filters_by_event_type_autonomy_and_risk_level() -> None:
    action_id = client.post("/actions/execute", json=bulk_delete_payload()).json()[
        "action_id"
    ]

    response = client.get(
        "/audit",
        params={
            "action_id": action_id,
            "event_type": "REVIEW_REQUIRED",
            "autonomy_level": "FULL_REVIEW",
            "risk_level": "HIGH",
        },
    )

    assert response.status_code == 200
    assert [record["event_type"] for record in response.json()] == ["REVIEW_REQUIRED"]


def test_audit_records_cannot_be_modified_through_public_api() -> None:
    action_id = client.post("/actions/execute", json=read_payload()).json()["action_id"]
    audit_record = _first_audit_record(action_id)

    response = client.patch(
        f"/audit/{audit_record['id']}",
        json={"event_type": "REVIEW_APPROVED"},
    )

    assert response.status_code == 405


def test_audit_records_cannot_be_deleted_through_public_api() -> None:
    action_id = client.post("/actions/execute", json=read_payload()).json()["action_id"]
    audit_record = _first_audit_record(action_id)

    response = client.delete(f"/audit/{audit_record['id']}")

    assert response.status_code == 405
    assert client.get(f"/audit/{audit_record['id']}").status_code == 200


def test_initial_audit_failure_prevents_execution(monkeypatch) -> None:
    test_client = TestClient(app, raise_server_exceptions=False)
    executed = False

    def fail_audit(**kwargs) -> None:
        raise RuntimeError("audit unavailable")

    def track_execution(**kwargs) -> None:
        nonlocal executed
        executed = True
        raise AssertionError("Executor should not be called")

    monkeypatch.setattr(workflow.audit_service, "create_audit_event", fail_audit)
    monkeypatch.setattr(workflow.executor, "execute", track_execution)

    response = test_client.post("/actions/execute", json=read_payload())

    assert response.status_code == 500
    assert executed is False
    with SessionLocal() as db:
        stored_action = db.scalar(
            select(AgentActionModel).where(
                AgentActionModel.target == "audit_test_users",
                AgentActionModel.description == "Read user information",
            )
        )
        assert stored_action is None


def _audit_events(action_id: str) -> list[str]:
    response = client.get(f"/audit?action_id={action_id}")
    assert response.status_code == 200
    return [record["event_type"] for record in response.json()]


def _first_audit_record(action_id: str) -> dict:
    response = client.get(
        "/audit",
        params={
            "action_id": action_id,
            "event_type": AuditEventType.ACTION_ASSESSED.value,
        },
    )
    assert response.status_code == 200
    records = response.json()
    assert len(records) == 1
    return records[0]


def _cleanup_audit_test_rows() -> None:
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
