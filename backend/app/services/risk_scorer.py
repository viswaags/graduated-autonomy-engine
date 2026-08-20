from typing import Any

from app.schemas.agent_action import ActionType, AgentActionCreate
from app.schemas.risk_assessment import (
    AutonomyLevel,
    DimensionScores,
    RegulatoryCategory,
    RiskAssessment,
    RiskLevel,
)


REVERSIBILITY_SCORES: dict[str, float] = {
    ActionType.READ.value: 0.0,
    ActionType.UPDATE.value: 6.0,
    ActionType.DELETE.value: 9.0,
    ActionType.BULK_DELETE.value: 10.0,
}

REGULATORY_SCORES: dict[str, float] = {
    RegulatoryCategory.GENERAL.value: 0.0,
    RegulatoryCategory.INTERNAL.value: 2.0,
    RegulatoryCategory.FINANCIAL.value: 6.0,
    RegulatoryCategory.PII.value: 7.0,
    RegulatoryCategory.HEALTHCARE.value: 8.0,
    RegulatoryCategory.LEGAL.value: 10.0,
    RegulatoryCategory.UNKNOWN.value: 6.0,
}

LOW_CONFIDENCE_THRESHOLD = 0.70
UNKNOWN_REVERSIBILITY_SCORE = 10.0
UNKNOWN_DATA_SCOPE_SCORE = 9.0
UNKNOWN_REGULATORY_SCORE = 6.0


def assess_risk(action: AgentActionCreate) -> RiskAssessment:
    action_type = _enum_value(action.action_type)
    parameters = action.parameters

    reversibility_score, reversibility_unknown = _score_reversibility(action_type)
    data_scope_score, data_scope_unknown = _score_data_scope(action_type, parameters)
    regulatory_score, regulatory_category, regulatory_unknown = _score_regulatory(parameters)

    base_risk = _calculate_base_risk(
        reversibility=reversibility_score,
        data_scope=data_scope_score,
        regulatory=regulatory_score,
    )
    risk_level = _risk_level_for_score(base_risk)
    autonomy_level = _autonomy_level_for_score(base_risk)

    required_risk_unknown = (
        reversibility_unknown or data_scope_unknown or regulatory_unknown
    )
    if required_risk_unknown and autonomy_level == AutonomyLevel.AUTONOMOUS:
        autonomy_level = AutonomyLevel.CONFIRM

    confidence_escalated = _is_low_confidence(action.confidence)
    if confidence_escalated:
        autonomy_level = _escalate_autonomy_level(autonomy_level)

    if regulatory_category in {
        RegulatoryCategory.HEALTHCARE.value,
        RegulatoryCategory.LEGAL.value,
    } and autonomy_level == AutonomyLevel.AUTONOMOUS:
        autonomy_level = AutonomyLevel.CONFIRM

    return RiskAssessment(
        base_risk=base_risk,
        final_risk=base_risk,
        risk_level=risk_level,
        autonomy_level=autonomy_level,
        dimension_scores=DimensionScores(
            reversibility=reversibility_score,
            data_scope=data_scope_score,
            regulatory=regulatory_score,
        ),
        confidence=action.confidence,
        confidence_escalated=confidence_escalated,
        explanation=[
            f"Reversibility score {reversibility_score:g} from action type {action_type or 'UNKNOWN'}.",
            f"Data scope score {data_scope_score:g} from record_count {parameters.get('record_count', 'UNKNOWN')}.",
            f"Regulatory score {regulatory_score:g} from category {regulatory_category}.",
            "Base risk = 0.45 x reversibility + 0.40 x data scope + 0.15 x regulatory.",
            "Confidence escalates autonomy by one tier when below 0.70 or missing.",
        ],
    )


def _score_reversibility(action_type: str | None) -> tuple[float, bool]:
    if action_type in REVERSIBILITY_SCORES:
        return REVERSIBILITY_SCORES[action_type], False
    return UNKNOWN_REVERSIBILITY_SCORE, True


def _score_data_scope(
    action_type: str | None,
    parameters: dict[str, Any],
) -> tuple[float, bool]:
    record_count = parameters.get("record_count")
    if record_count is None:
        if action_type == ActionType.READ.value:
            return 0.0, False
        return UNKNOWN_DATA_SCOPE_SCORE, True

    if not isinstance(record_count, int) or isinstance(record_count, bool):
        return UNKNOWN_DATA_SCOPE_SCORE, True

    if record_count <= 0:
        return 0.0, False
    if record_count == 1:
        return 3.0, False
    if record_count <= 10:
        return 5.0, False
    if record_count <= 100:
        return 7.0, False
    if record_count <= 1000:
        return 9.0, False
    return 10.0, False


def _score_regulatory(parameters: dict[str, Any]) -> tuple[float, str, bool]:
    category = parameters.get("regulatory_category")
    if not isinstance(category, str) or not category.strip():
        return UNKNOWN_REGULATORY_SCORE, RegulatoryCategory.UNKNOWN.value, True

    normalized_category = category.strip().upper()
    if normalized_category not in REGULATORY_SCORES:
        return UNKNOWN_REGULATORY_SCORE, RegulatoryCategory.UNKNOWN.value, True

    return REGULATORY_SCORES[normalized_category], normalized_category, False


def _calculate_base_risk(
    *,
    reversibility: float,
    data_scope: float,
    regulatory: float,
) -> float:
    base_risk = (0.45 * reversibility) + (0.40 * data_scope) + (0.15 * regulatory)
    return round(min(max(base_risk, 0.0), 10.0), 2)


def _risk_level_for_score(score: float) -> RiskLevel:
    if score < 2.50:
        return RiskLevel.LOW
    if score < 6.50:
        return RiskLevel.MEDIUM
    return RiskLevel.HIGH


def _autonomy_level_for_score(score: float) -> AutonomyLevel:
    if score < 2.50:
        return AutonomyLevel.AUTONOMOUS
    if score < 6.50:
        return AutonomyLevel.CONFIRM
    return AutonomyLevel.FULL_REVIEW


def _is_low_confidence(confidence: float | None) -> bool:
    return confidence is None or confidence < LOW_CONFIDENCE_THRESHOLD


def _escalate_autonomy_level(autonomy_level: AutonomyLevel) -> AutonomyLevel:
    if autonomy_level == AutonomyLevel.AUTONOMOUS:
        return AutonomyLevel.CONFIRM
    if autonomy_level == AutonomyLevel.CONFIRM:
        return AutonomyLevel.FULL_REVIEW
    return AutonomyLevel.FULL_REVIEW


def _enum_value(value: Any) -> str | None:
    enum_value = getattr(value, "value", None)
    if isinstance(enum_value, str):
        return enum_value
    if isinstance(value, str):
        return value
    return None
