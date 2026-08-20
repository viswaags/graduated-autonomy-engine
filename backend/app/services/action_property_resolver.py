import logging
import re

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.schemas.agent_action import ActionType, AgentActionCreate
from app.schemas.resolved_action import ResolvedAction, ResolvedProperties

logger = logging.getLogger(__name__)

_SAFE_IDENTIFIER_RE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")

RESOURCE_METADATA: dict[str, dict[str, str]] = {
    "demo_users": {"regulatory_category": "PII"},
    "test_users": {"regulatory_category": "GENERAL"},
    "agent_run_users": {"regulatory_category": "GENERAL"},
    "audit_test_users": {"regulatory_category": "GENERAL"},
}

_TABLE_EXISTS_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM information_schema.tables WHERE table_name = :table_name)"
)


def _is_safe_identifier(name: str) -> bool:
    return bool(_SAFE_IDENTIFIER_RE.match(name))


class PropertyResolutionError(Exception):
    pass


def resolve_action_properties(
    action: AgentActionCreate,
    db: Session,
) -> ResolvedAction:
    resolved_props = ResolvedProperties(
        original_regulatory_category=action.parameters.get("regulatory_category"),
        original_record_count=action.parameters.get("record_count"),
    )

    target = action.target
    if not _is_safe_identifier(target):
        logger.warning("Rejected unsafe target identifier: %r", target)
        resolved_props.resolved_regulatory_category = "UNKNOWN"
        resolved_props.regulatory_category_resolved = False
        resolved_props.resolution_source = "unsafe_target"
        resolved_props.record_count_resolved = False
        resolved_props.resolved_record_count = None
        resolved_parameters = dict(action.parameters)
        resolved_parameters["regulatory_category"] = "UNKNOWN"
        resolved_parameters["record_count"] = None
        return ResolvedAction(
            action_type=action.action_type,
            description=action.description,
            target=action.target,
            parameters=resolved_parameters,
            confidence=action.confidence,
            original_parameters=dict(action.parameters),
            resolved_properties=resolved_props,
        )

    regulatory_category = _resolve_regulatory_category(action, db, resolved_props)
    record_count = _resolve_record_count(action, db, resolved_props)

    resolved_parameters = dict(action.parameters)
    resolved_parameters["regulatory_category"] = regulatory_category
    resolved_parameters["record_count"] = record_count

    return ResolvedAction(
        action_type=action.action_type,
        description=action.description,
        target=action.target,
        parameters=resolved_parameters,
        confidence=action.confidence,
        original_parameters=dict(action.parameters),
        resolved_properties=resolved_props,
    )


def _resolve_regulatory_category(
    action: AgentActionCreate,
    db: Session,
    resolved_props: ResolvedProperties,
) -> str:
    target = action.target
    if target in RESOURCE_METADATA:
        authoritative_category = RESOURCE_METADATA[target].get("regulatory_category")
        if authoritative_category:
            gemini_category = resolved_props.original_regulatory_category
            if gemini_category and gemini_category.upper() != authoritative_category.upper():
                logger.warning(
                    "Overriding Gemini regulatory_category %s with authoritative %s for target %s",
                    gemini_category,
                    authoritative_category,
                    target,
                )
            resolved_props.resolved_regulatory_category = authoritative_category
            resolved_props.regulatory_category_resolved = True
            resolved_props.resolution_source = "server_metadata"
            return authoritative_category

    resolved_props.resolved_regulatory_category = "UNKNOWN"
    resolved_props.regulatory_category_resolved = False
    resolved_props.resolution_source = "no_server_metadata"
    return "UNKNOWN"


def _resolve_record_count(
    action: AgentActionCreate,
    db: Session,
    resolved_props: ResolvedProperties,
) -> int | None:
    target = action.target
    action_type = action.action_type

    if not _table_exists(target, db):
        resolved_props.record_count_resolved = False
        resolved_props.resolved_record_count = None
        return None

    if action_type == ActionType.READ:
        filters = _extract_filters(action)
        if filters:
            count = _safe_count(target, db, filters=filters)
        else:
            count = _safe_count(target, db)
        if count is not None:
            resolved_props.resolved_record_count = count
            resolved_props.record_count_resolved = True
            if resolved_props.resolution_source == "gemini":
                resolved_props.resolution_source = "count_query"
            return count
        resolved_props.record_count_resolved = False
        resolved_props.resolved_record_count = None
        return None

    if action_type == ActionType.UPDATE:
        filters = _extract_filters(action)
        if filters:
            count = _safe_count(target, db, filters=filters)
        else:
            count = _safe_count(target, db)
        if count is not None:
            resolved_props.resolved_record_count = count
            resolved_props.record_count_resolved = True
            if resolved_props.resolution_source == "gemini":
                resolved_props.resolution_source = "count_query"
            return count
        resolved_props.record_count_resolved = False
        resolved_props.resolved_record_count = None
        return None

    if action_type in {ActionType.DELETE, ActionType.BULK_DELETE}:
        filters = _extract_filters(action)
        if filters:
            count = _safe_count(target, db, filters=filters)
        else:
            count = _safe_count(target, db)
        if count is not None:
            resolved_props.resolved_record_count = count
            resolved_props.record_count_resolved = True
            if resolved_props.resolution_source == "gemini":
                resolved_props.resolution_source = "count_query"
            return count
        resolved_props.record_count_resolved = False
        resolved_props.resolved_record_count = None
        return None

    resolved_props.record_count_resolved = False
    resolved_props.resolved_record_count = None
    return None


def _table_exists(table_name: str, db: Session) -> bool:
    try:
        result = db.execute(_TABLE_EXISTS_SQL, {"table_name": table_name})
        return bool(result.scalar())
    except Exception:
        return False


def _safe_count(
    table_name: str,
    db: Session,
    filters: dict[str, object] | None = None,
) -> int | None:
    if not _is_safe_identifier(table_name):
        logger.warning("Rejected unsafe table name in count query: %r", table_name)
        return None
    if filters:
        for key in filters:
            if not _is_safe_identifier(key):
                logger.warning("Rejected unsafe filter key in count query: %r", key)
                return None
    try:
        count_query = text(f"SELECT COUNT(*) FROM {table_name}")
        if filters:
            where_clauses = []
            params: dict[str, object] = {}
            for key, value in filters.items():
                param_name = f"filter_{key}"
                where_clauses.append(f"{key} = :{param_name}")
                params[param_name] = value
            count_query = text(
                f"SELECT COUNT(*) FROM {table_name} WHERE {' AND '.join(where_clauses)}"
            )
            result = db.execute(count_query, params)
        else:
            result = db.execute(count_query)
        return int(result.scalar() or 0)
    except Exception:
        db.rollback()
        return None


def _extract_filters(action: AgentActionCreate) -> dict[str, object]:
    filters: dict[str, object] = {}
    skip_keys = {"record_count", "regulatory_category", "set_values"}
    for key, value in action.parameters.items():
        if key in skip_keys:
            continue
        if not _is_safe_identifier(key):
            continue
        if isinstance(value, (str, int, float, bool)):
            filters[key] = value
    return filters
