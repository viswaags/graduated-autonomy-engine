import pytest

from app.schemas.agent_action import ActionType, AgentActionCreate
from app.schemas.risk_assessment import AutonomyLevel, RiskLevel
from app.services.risk_scorer import (
    _autonomy_level_for_score,
    _risk_level_for_score,
    _score_data_scope,
    assess_risk,
)


AUTONOMY_ORDER = {
    AutonomyLevel.AUTONOMOUS: 0,
    AutonomyLevel.CONFIRM: 1,
    AutonomyLevel.FULL_REVIEW: 2,
}


def action_payload(
    *,
    action_type: str = "UPDATE",
    record_count: int | None = 1,
    regulatory_category: str | None = "GENERAL",
    confidence: float | None = 0.90,
) -> dict:
    parameters = {"user_id": 101}
    if record_count is not None:
        parameters["record_count"] = record_count
    if regulatory_category is not None:
        parameters["regulatory_category"] = regulatory_category

    payload = {
        "action_type": action_type,
        "description": "Assess proposed action",
        "target": "users",
        "parameters": parameters,
    }
    if confidence is not None:
        payload["confidence"] = confidence
    return payload


def assess_payload(payload: dict):
    return assess_risk(AgentActionCreate.model_validate(payload))


def test_scenario_read_only_is_autonomous_low_risk() -> None:
    assessment = assess_payload(
        {
            "action_type": "READ",
            "description": "Read user information",
            "target": "users",
            "parameters": {
                "user_id": 101,
                "record_count": 0,
                "regulatory_category": "GENERAL",
            },
            "confidence": 0.95,
        }
    )

    assert assessment.base_risk == 0.0
    assert assessment.final_risk == 0.0
    assert assessment.risk_level == RiskLevel.LOW
    assert assessment.autonomy_level == AutonomyLevel.AUTONOMOUS
    assert assessment.confidence_escalated is False


def test_scenario_single_record_update_requires_confirmation() -> None:
    assessment = assess_payload(
        {
            "action_type": "UPDATE",
            "description": "Update user 101 department",
            "target": "users",
            "parameters": {
                "user_id": 101,
                "department": "AI",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
            "confidence": 0.90,
        }
    )

    assert assessment.dimension_scores.reversibility == 6.0
    assert assessment.dimension_scores.data_scope == 3.0
    assert assessment.dimension_scores.regulatory == 0.0
    assert assessment.base_risk == 3.90
    assert assessment.risk_level == RiskLevel.MEDIUM
    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


def test_scenario_bulk_delete_requires_full_review() -> None:
    assessment = assess_payload(
        {
            "action_type": "BULK_DELETE",
            "description": "Delete 10000 inactive users",
            "target": "users",
            "parameters": {
                "record_count": 10000,
                "regulatory_category": "GENERAL",
            },
            "confidence": 0.99,
        }
    )

    assert assessment.dimension_scores.reversibility == 10.0
    assert assessment.dimension_scores.data_scope == 10.0
    assert assessment.dimension_scores.regulatory == 0.0
    assert assessment.base_risk == 8.50
    assert assessment.risk_level == RiskLevel.HIGH
    assert assessment.autonomy_level == AutonomyLevel.FULL_REVIEW


@pytest.mark.parametrize(
    ("action_type", "expected_score"),
    [
        (ActionType.READ, 0.0),
        (ActionType.UPDATE, 6.0),
        (ActionType.DELETE, 9.0),
        (ActionType.BULK_DELETE, 10.0),
    ],
)
def test_all_supported_action_types(action_type: ActionType, expected_score: float) -> None:
    assessment = assess_payload(action_payload(action_type=action_type.value))

    assert assessment.dimension_scores.reversibility == expected_score


@pytest.mark.parametrize(
    ("record_count", "expected_score"),
    [
        (0, 0.0),
        (1, 3.0),
        (2, 5.0),
        (10, 5.0),
        (11, 7.0),
        (100, 7.0),
        (101, 9.0),
        (1000, 9.0),
        (1001, 10.0),
    ],
)
def test_data_scope_score_boundary_values(
    record_count: int,
    expected_score: float,
) -> None:
    score, unknown = _score_data_scope(
        ActionType.UPDATE.value,
        {"record_count": record_count},
    )

    assert score == expected_score
    assert unknown is False


def test_confidence_exactly_point_seven_does_not_escalate() -> None:
    assessment = assess_payload(
        action_payload(action_type="READ", record_count=0, confidence=0.70)
    )

    assert assessment.confidence_escalated is False
    assert assessment.autonomy_level == AutonomyLevel.AUTONOMOUS


def test_confidence_below_point_seven_escalates_one_tier() -> None:
    assessment = assess_payload(
        action_payload(action_type="READ", record_count=0, confidence=0.69)
    )

    assert assessment.confidence_escalated is True
    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


def test_missing_confidence_escalates_one_tier() -> None:
    assessment = assess_payload(
        action_payload(action_type="READ", record_count=0, confidence=None)
    )

    assert assessment.confidence is None
    assert assessment.confidence_escalated is True
    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


def test_unknown_data_scope_is_not_routed_below_confirm() -> None:
    assessment = assess_payload(action_payload(record_count=None))

    assert assessment.dimension_scores.data_scope == 9.0
    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


def test_read_without_explicit_scope_uses_read_only_scope_zero() -> None:
    assessment = assess_payload(action_payload(action_type="READ", record_count=None))

    assert assessment.dimension_scores.data_scope == 0.0
    assert assessment.autonomy_level == AutonomyLevel.AUTONOMOUS


def test_unknown_regulatory_category_is_not_routed_below_confirm() -> None:
    assessment = assess_payload(
        action_payload(action_type="READ", record_count=0, regulatory_category=None)
    )

    assert assessment.dimension_scores.regulatory == 6.0
    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


@pytest.mark.parametrize("regulatory_category", ["HEALTHCARE", "LEGAL"])
def test_regulatory_safety_floor_prevents_autonomous(
    regulatory_category: str,
) -> None:
    assessment = assess_payload(
        action_payload(
            action_type="READ",
            record_count=0,
            regulatory_category=regulatory_category,
            confidence=0.95,
        )
    )

    assert assessment.autonomy_level == AutonomyLevel.CONFIRM


@pytest.mark.parametrize(
    ("score", "risk_level", "autonomy_level"),
    [
        (0.0, RiskLevel.LOW, AutonomyLevel.AUTONOMOUS),
        (2.49, RiskLevel.LOW, AutonomyLevel.AUTONOMOUS),
        (2.50, RiskLevel.MEDIUM, AutonomyLevel.CONFIRM),
        (6.49, RiskLevel.MEDIUM, AutonomyLevel.CONFIRM),
        (6.50, RiskLevel.HIGH, AutonomyLevel.FULL_REVIEW),
        (10.0, RiskLevel.HIGH, AutonomyLevel.FULL_REVIEW),
    ],
)
def test_risk_threshold_boundaries(
    score: float,
    risk_level: RiskLevel,
    autonomy_level: AutonomyLevel,
) -> None:
    assert _risk_level_for_score(score) == risk_level
    assert _autonomy_level_for_score(score) == autonomy_level


def test_repeated_scoring_is_deterministic() -> None:
    action = AgentActionCreate.model_validate(action_payload())

    first_assessment = assess_risk(action)
    second_assessment = assess_risk(action)

    assert first_assessment == second_assessment


def test_low_confidence_can_only_escalate_and_never_reduce() -> None:
    high_confidence = assess_payload(
        action_payload(action_type="BULK_DELETE", record_count=10000, confidence=0.99)
    )
    low_confidence = assess_payload(
        action_payload(action_type="BULK_DELETE", record_count=10000, confidence=0.10)
    )

    assert AUTONOMY_ORDER[low_confidence.autonomy_level] >= AUTONOMY_ORDER[
        high_confidence.autonomy_level
    ]
    assert low_confidence.autonomy_level == AutonomyLevel.FULL_REVIEW


def test_invalid_input_is_rejected() -> None:
    with pytest.raises(ValueError):
        AgentActionCreate.model_validate(action_payload(action_type="ARCHIVE"))
