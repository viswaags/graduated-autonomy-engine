import pytest
from pydantic import ValidationError

from app.db import Base, SessionLocal, engine, is_database_connected
from app.models.agent_action import AgentActionModel
from app.schemas.agent_action import ActionType, AgentAction, AgentActionCreate


def valid_action_payload() -> dict:
    return {
        "action_type": "UPDATE",
        "description": "Update the department of user 102 to AI",
        "target": "users",
        "parameters": {
            "user_id": 102,
            "department": "AI",
        },
        "confidence": 0.92,
    }


def test_valid_action_creation() -> None:
    action = AgentActionCreate.model_validate(valid_action_payload())

    assert action.action_type == ActionType.UPDATE
    assert action.description == "Update the department of user 102 to AI"
    assert action.target == "users"
    assert action.parameters == {"user_id": 102, "department": "AI"}
    assert action.confidence == 0.92


@pytest.mark.parametrize("action_type", list(ActionType))
def test_each_supported_action_type(action_type: ActionType) -> None:
    payload = valid_action_payload()
    payload["action_type"] = action_type.value

    action = AgentActionCreate.model_validate(payload)

    assert action.action_type == action_type


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_invalid_confidence_values(confidence: float) -> None:
    payload = valid_action_payload()
    payload["confidence"] = confidence

    with pytest.raises(ValidationError):
        AgentActionCreate.model_validate(payload)


@pytest.mark.parametrize(
    "field_name",
    ["action_type", "description", "target", "parameters"],
)
def test_missing_required_fields(field_name: str) -> None:
    payload = valid_action_payload()
    payload.pop(field_name)

    with pytest.raises(ValidationError):
        AgentActionCreate.model_validate(payload)


def test_missing_confidence_is_allowed_for_policy_escalation() -> None:
    payload = valid_action_payload()
    payload.pop("confidence")

    action = AgentActionCreate.model_validate(payload)

    assert action.confidence is None


def test_invalid_action_type() -> None:
    payload = valid_action_payload()
    payload["action_type"] = "ARCHIVE"

    with pytest.raises(ValidationError):
        AgentActionCreate.model_validate(payload)


def test_empty_description_is_invalid() -> None:
    payload = valid_action_payload()
    payload["description"] = "   "

    with pytest.raises(ValidationError):
        AgentActionCreate.model_validate(payload)


def test_parameters_must_be_an_object() -> None:
    payload = valid_action_payload()
    payload["parameters"] = ["user_id", 102]

    with pytest.raises(ValidationError):
        AgentActionCreate.model_validate(payload)


def test_agent_action_can_be_persisted_and_retrieved() -> None:
    if not is_database_connected():
        pytest.skip("PostgreSQL database is unavailable")

    Base.metadata.create_all(bind=engine, tables=[AgentActionModel.__table__])

    action_id = None
    with SessionLocal() as db:
        action = AgentActionModel(
            action_type=ActionType.UPDATE.value,
            description="Update the department of user 102 to AI",
            target="users",
            parameters={"user_id": 102, "department": "AI"},
            confidence=0.92,
        )
        try:
            db.add(action)
            db.commit()
            db.refresh(action)
            action_id = action.id

            retrieved = db.get(AgentActionModel, action_id)

            assert retrieved is not None
            assert retrieved.action_type == ActionType.UPDATE.value
            assert retrieved.parameters == {"user_id": 102, "department": "AI"}
            assert retrieved.confidence == 0.92

            serialized = AgentAction.model_validate(retrieved)
            assert serialized.id == action_id
            assert serialized.action_type == ActionType.UPDATE
        finally:
            if action_id is not None:
                stored_action = db.get(AgentActionModel, action_id)
                if stored_action is not None:
                    db.delete(stored_action)
                    db.commit()
