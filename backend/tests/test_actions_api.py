from fastapi.testclient import TestClient

from app.main import app


client = TestClient(app)


def test_assess_action_endpoint_returns_risk_assessment() -> None:
    response = client.post(
        "/actions/assess",
        json={
            "action_type": "UPDATE",
            "description": "Update user 101 department to AI",
            "target": "users",
            "parameters": {
                "user_id": 101,
                "department": "AI",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
            "confidence": 0.90,
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["base_risk"] == 3.90
    assert body["final_risk"] == 3.90
    assert body["risk_level"] == "MEDIUM"
    assert body["autonomy_level"] == "CONFIRM"
    assert body["dimension_scores"] == {
        "reversibility": 6.0,
        "data_scope": 3.0,
        "regulatory": 0.0,
    }
    assert body["confidence"] == 0.90
    assert body["confidence_escalated"] is False
    assert body["explanation"]


def test_assess_action_endpoint_rejects_invalid_action_type() -> None:
    response = client.post(
        "/actions/assess",
        json={
            "action_type": "ARCHIVE",
            "description": "Archive user",
            "target": "users",
            "parameters": {"record_count": 1, "regulatory_category": "GENERAL"},
            "confidence": 0.90,
        },
    )

    assert response.status_code == 422
