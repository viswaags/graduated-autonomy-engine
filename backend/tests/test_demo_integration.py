"""Integration tests for demo_users governance workflow against real PostgreSQL.

Gemini is mocked for determinism; all DB operations are real.
"""
import uuid
from unittest.mock import patch, MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import SessionLocal, engine, Base
from app.main import app
from app.models.demo_users import DemoUser
from app.services.action_property_resolver import RESOURCE_METADATA
from app.services.demo_seed import SEED_DATA, seed_demo_users
from app.services.risk_scorer import assess_risk
from app.schemas.agent_action import AgentActionCreate, ActionType
from app.tools.demo_executor import DemoActionExecutor

client = TestClient(app, raise_server_exceptions=False)


def _mock_gemini(action_type, target, params, confidence=0.95):
    mock_action = AgentActionCreate(
        action_type=action_type,
        description=f"Mock {action_type.value} on {target}",
        target=target,
        parameters=params,
        confidence=confidence,
    )
    mock_client = MagicMock()
    mock_client.parse_action.return_value = mock_action
    return mock_client


@pytest.fixture(autouse=True)
def setup_and_teardown():
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_demo_users(db)
        db.commit()
    yield
    with SessionLocal() as db:
        db.execute(text("DELETE FROM audit_logs"))
        db.execute(text("DELETE FROM review_items"))
        db.execute(text("DELETE FROM confirmation_requests"))
        db.execute(text("DELETE FROM agent_actions"))
        db.execute(text("DELETE FROM demo_users"))
        db.commit()


class TestResourceMetadata:
    def test_demo_users_registered_as_pii(self):
        assert RESOURCE_METADATA["demo_users"]["regulatory_category"] == "PII"

    def test_resolver_overrides_regulatory_to_pii(self):
        with SessionLocal() as db:
            action = AgentActionCreate(
                action_type=ActionType.READ,
                description="test",
                target="demo_users",
                parameters={"record_count": 1, "regulatory_category": "GENERAL"},
            )
            from app.services.action_property_resolver import resolve_action_properties
            resolved = resolve_action_properties(action, db)
            assert resolved.parameters["regulatory_category"] == "PII"
            assert resolved.resolved_properties.regulatory_category_resolved is True


class TestSeedData:
    def test_seed_creates_five_users(self):
        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5

    def test_seed_user_101_is_viswa(self):
        with SessionLocal() as db:
            user = db.execute(
                text("SELECT name, department, active FROM demo_users WHERE user_id = 101")
            ).fetchone()
            assert user is not None
            assert user.name == "Viswa"
            assert user.department == "CSE"
            assert user.active is True

    def test_inactive_users_are_103_104_105(self):
        with SessionLocal() as db:
            inactive = db.execute(
                text("SELECT user_id FROM demo_users WHERE active = false ORDER BY user_id")
            ).fetchall()
            assert [r.user_id for r in inactive] == [103, 104, 105]

    def test_reset_endpoint_restores_data(self):
        with SessionLocal() as db:
            db.execute(text("DELETE FROM demo_users"))
            db.commit()

        response = client.post("/demo/reset")
        assert response.status_code == 200
        body = response.json()
        assert body["after"] == 5
        assert body["before"] == 0

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5


class TestReadScenario:
    def test_read_user_101_autonomous(self):
        mock_client = _mock_gemini(
            ActionType.READ, "demo_users",
            {"user_id": 101, "email": "viswa@example.com", "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Read the department of user 101 in demo_users"
            })
        assert response.status_code == 200
        body = response.json()
        workflow = body["workflow"]
        assert workflow["status"] == "EXECUTED"
        assert workflow["autonomy_level"] == "AUTONOMOUS"
        assert workflow["risk_level"] == "LOW"
        assert body["resolved_action"]["parameters"]["regulatory_category"] == "PII"

    def test_read_user_101_returns_cse(self):
        mock_client = _mock_gemini(
            ActionType.READ, "demo_users",
            {"user_id": 101, "email": "viswa@example.com", "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Read the department of user 101 in demo_users"
            })
        body = response.json()
        result = body["workflow"]["execution_result"]["result"]
        assert result["found"] is True
        assert result["result"]["department"] == "CSE"
        assert result["result"]["user_id"] == 101

    def test_read_creates_audit_record(self):
        mock_client = _mock_gemini(
            ActionType.READ, "demo_users",
            {"user_id": 101, "email": "viswa@example.com", "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            client.post("/agent/run", json={
                "message": "Read the department of user 101 in demo_users"
            })
        response = client.get("/audit")
        assert response.status_code == 200
        records = response.json()
        assert len(records) >= 2
        event_types = {r["event_type"] for r in records}
        assert "ACTION_ASSESSED" in event_types
        assert "ACTION_EXECUTED" in event_types


class TestUpdateScenario:
    def test_update_creates_confirmation_not_execution(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        assert response.status_code == 200
        body = response.json()
        workflow = body["workflow"]
        assert workflow["status"] == "AWAITING_CONFIRMATION"
        assert workflow["autonomy_level"] == "CONFIRM"

    def test_update_does_not_modify_before_confirmation(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        body = response.json()
        action_id = body["workflow"]["action_id"]

        with SessionLocal() as db:
            dept = db.execute(
                text("SELECT department FROM demo_users WHERE user_id = 101")
            ).scalar()
            assert dept == "CSE"

        confirm_response = client.post(f"/actions/{action_id}/confirm")
        assert confirm_response.status_code == 200

        with SessionLocal() as db:
            dept = db.execute(
                text("SELECT department FROM demo_users WHERE user_id = 101")
            ).scalar()
            assert dept == "AI"

    def test_update_confirmation_creates_full_audit_lifecycle(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        body = response.json()
        action_id = body["workflow"]["action_id"]

        client.post(f"/actions/{action_id}/confirm")

        audit_response = client.get("/audit", params={"action_id": action_id})
        records = audit_response.json()
        event_types = [r["event_type"] for r in records]
        assert "ACTION_ASSESSED" in event_types
        assert "CONFIRMATION_REQUIRED" in event_types
        assert "CONFIRMATION_APPROVED" in event_types
        assert "ACTION_EXECUTED" in event_types

    def test_rejected_update_does_not_modify_demo_users(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        body = response.json()
        action_id = body["workflow"]["action_id"]

        reject_response = client.post(f"/actions/{action_id}/reject")
        assert reject_response.status_code == 200
        assert reject_response.json()["status"] == "REJECTED"

        with SessionLocal() as db:
            dept = db.execute(
                text("SELECT department FROM demo_users WHERE user_id = 101")
            ).scalar()
            assert dept == "CSE"

    def test_resolver_overrides_gemini_record_count(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 999, "regulatory_category": "GENERAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        body = response.json()
        resolved = body["resolved_action"]
        assert resolved["resolved_properties"]["record_count_resolved"] is True
        assert resolved["parameters"]["record_count"] == 1

    def test_resolver_overrides_gemini_regulatory(self):
        mock_client = _mock_gemini(
            ActionType.UPDATE, "demo_users",
            {"user_id": 101, "set_values": {"department": "AI"}, "record_count": 5, "regulatory_category": "GENERAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Update the department of user 101 in demo_users to AI"
            })
        body = response.json()
        resolved = body["resolved_action"]
        assert resolved["resolved_properties"]["regulatory_category_resolved"] is True
        assert resolved["parameters"]["regulatory_category"] == "PII"


class TestBulkDeleteScenario:
    def test_bulk_delete_creates_review_not_execution(self):
        mock_client = _mock_gemini(
            ActionType.BULK_DELETE, "demo_users",
            {"active": False, "record_count": 100, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Delete all inactive users from demo_users"
            })
        assert response.status_code == 200
        body = response.json()
        workflow = body["workflow"]
        assert workflow["status"] == "PENDING_REVIEW"
        assert workflow["autonomy_level"] == "FULL_REVIEW"
        assert workflow["risk_level"] == "HIGH"

    def test_bulk_delete_does_not_modify_before_approval(self):
        mock_client = _mock_gemini(
            ActionType.BULK_DELETE, "demo_users",
            {"active": False, "record_count": 100, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Delete all inactive users from demo_users"
            })
        body = response.json()
        review_id = body["workflow"]["review_id"]

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5

        approve_response = client.post(f"/reviews/{review_id}/approve")
        assert approve_response.status_code == 200

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 2

            remaining = db.execute(
                text("SELECT user_id FROM demo_users ORDER BY user_id")
            ).fetchall()
            assert [r.user_id for r in remaining] == [101, 102]

    def test_bulk_delete_creates_full_audit_lifecycle(self):
        mock_client = _mock_gemini(
            ActionType.BULK_DELETE, "demo_users",
            {"active": False, "record_count": 100, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Delete all inactive users from demo_users"
            })
        body = response.json()
        review_id = body["workflow"]["review_id"]
        action_id = body["workflow"]["action_id"]

        client.post(f"/reviews/{review_id}/approve")

        audit_response = client.get("/audit", params={"action_id": action_id})
        records = audit_response.json()
        event_types = [r["event_type"] for r in records]
        assert "ACTION_ASSESSED" in event_types
        assert "REVIEW_REQUIRED" in event_types
        assert "REVIEW_APPROVED" in event_types
        assert "ACTION_EXECUTED" in event_types

    def test_rejected_bulk_delete_preserves_all_users(self):
        mock_client = _mock_gemini(
            ActionType.BULK_DELETE, "demo_users",
            {"active": False, "record_count": 100, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Delete all inactive users from demo_users"
            })
        body = response.json()
        review_id = body["workflow"]["review_id"]

        reject_response = client.post(f"/reviews/{review_id}/reject")
        assert reject_response.status_code == 200

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5

    def test_bulk_delete_resolver_obtains_actual_count(self):
        mock_client = _mock_gemini(
            ActionType.BULK_DELETE, "demo_users",
            {"active": False, "record_count": 100, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Delete all inactive users from demo_users"
            })
        body = response.json()
        resolved = body["resolved_action"]
        assert resolved["resolved_properties"]["record_count_resolved"] is True
        assert resolved["parameters"]["record_count"] == 3
        assert resolved["resolved_properties"]["resolved_regulatory_category"] == "PII"


class TestExecutorSecurity:
    def test_executor_only_handles_demo_users(self):
        executor = DemoActionExecutor()
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="test",
            target="users",
            parameters={"user_id": 1},
        )
        test_id = uuid.uuid4()
        with SessionLocal() as db:
            result = executor.execute(action_id=test_id, action=action, db=db)
            assert result.result["target"] == "users"
            assert "found" not in result.result

    def test_gemini_cannot_generate_arbitrary_sql(self):
        response = client.post("/actions/execute", json={
            "action_type": "READ",
            "description": "SQL injection",
            "target": "demo_users",
            "parameters": {
                "user_id": "101; DROP TABLE demo_users; --",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
        })
        assert response.status_code == 200

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5

    def test_executor_validates_columns_not_arbitrary(self):
        executor = DemoActionExecutor()
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="test",
            target="demo_users",
            parameters={
                "user_id": 101,
                "department": "AI",
                "nonexistent_column": "test",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
        )
        test_id = uuid.uuid4()
        with SessionLocal() as db:
            result = executor.execute(action_id=test_id, action=action, db=db)
            assert "nonexistent_column" not in result.result.get("set_values", {})
            assert result.result["updated"] == 1

    def test_gemini_cannot_generate_arbitrary_sql_via_actions_endpoint(self):
        response = client.post("/actions/execute", json={
            "action_type": "DELETE",
            "description": "SQL injection",
            "target": "demo_users",
            "parameters": {
                "user_id": "101 OR 1=1",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
        })
        assert response.status_code == 200

        with SessionLocal() as db:
            count = db.execute(text("SELECT COUNT(*) FROM demo_users")).scalar()
            assert count == 5


class TestWorkflowIntegrity:
    def test_demo_reset_does_not_affect_audit_records(self):
        mock_client = _mock_gemini(
            ActionType.READ, "demo_users",
            {"user_id": 101, "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            client.post("/agent/run", json={
                "message": "Read the department of user 101 in demo_users"
            })
        audit_before = client.get("/audit").json()
        assert len(audit_before) >= 2

        client.post("/demo/reset")

        audit_after = client.get("/audit").json()
        assert len(audit_after) == len(audit_before)

    def test_read_result_shows_in_workflow_response(self):
        mock_client = _mock_gemini(
            ActionType.READ, "demo_users",
            {"user_id": 101, "email": "viswa@example.com", "record_count": 5, "regulatory_category": "INTERNAL"},
        )
        with patch("app.routes.agent.GeminiClient", return_value=mock_client):
            response = client.post("/agent/run", json={
                "message": "Read the department of user 101 in demo_users"
            })
        body = response.json()
        assert body["proposed_action"]["target"] == "demo_users"
        assert body["resolved_action"]["parameters"]["regulatory_category"] == "PII"
        assert body["workflow"]["execution_result"]["result"]["result"]["department"] == "CSE"

    def test_risk_dimensions_are_correct_for_single_record_pii_update(self):
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="Update user 101",
            target="demo_users",
            parameters={"user_id": 101, "department": "AI", "record_count": 1, "regulatory_category": "PII"},
            confidence=0.9,
        )
        assessment = assess_risk(action)
        assert assessment.dimension_scores.reversibility == 6.0
        assert assessment.dimension_scores.data_scope == 3.0
        assert assessment.dimension_scores.regulatory == 7.0
        expected = round(0.45 * 6.0 + 0.40 * 3.0 + 0.15 * 7.0, 2)
        assert assessment.base_risk == expected
        assert assessment.autonomy_level.value == "CONFIRM"

    def test_risk_dimensions_for_bulk_delete_pii_with_three_inactive(self):
        action = AgentActionCreate(
            action_type=ActionType.BULK_DELETE,
            description="Delete inactive",
            target="demo_users",
            parameters={"active": False, "record_count": 3, "regulatory_category": "PII"},
            confidence=0.95,
        )
        assessment = assess_risk(action)
        assert assessment.dimension_scores.reversibility == 10.0
        assert assessment.dimension_scores.data_scope == 5.0
        assert assessment.dimension_scores.regulatory == 7.0
        expected = round(0.45 * 10.0 + 0.40 * 5.0 + 0.15 * 7.0, 2)
        assert assessment.base_risk == expected
        assert assessment.autonomy_level.value == "FULL_REVIEW"
