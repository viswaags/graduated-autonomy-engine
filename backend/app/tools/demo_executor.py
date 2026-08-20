import logging
import uuid
from typing import Any

from sqlalchemy import delete, select, text, update
from sqlalchemy.orm import Session

from app.models.demo_users import DemoUser
from app.schemas.agent_action import ActionType, AgentActionCreate
from app.schemas.workflow import ExecutionResult

logger = logging.getLogger(__name__)

ALLOWED_TARGETS = {"demo_users"}

DEMO_USER_COLUMNS = {c.name for c in DemoUser.__table__.columns}

FILTER_KEYS = {"user_id", "id"}


class DemoActionExecutor:
    def __init__(self, db: Session | None = None) -> None:
        self._db = db

    def execute(
        self,
        *,
        action_id: uuid.UUID,
        action: AgentActionCreate,
        db: Session | None = None,
    ) -> ExecutionResult:
        db_session = db or self._db
        if db_session is None:
            raise RuntimeError("DemoActionExecutor requires a database session")

        if action.target not in ALLOWED_TARGETS:
            logger.warning("Target '%s' is not in allowed targets %s", action.target, ALLOWED_TARGETS)
            return ExecutionResult(
                success=False,
                action_id=action_id,
                message=f"Target '{action.target}' is not an allowed execution target",
                result={
                    "operation": action.action_type.value,
                    "target": action.target,
                    "error": f"Target '{action.target}' is not in the allowed targets",
                },
            )

        handlers = {
            ActionType.READ.value: self._read,
            ActionType.UPDATE.value: self._update,
            ActionType.DELETE.value: self._delete,
            ActionType.BULK_DELETE.value: self._bulk_delete,
        }

        handler = handlers.get(action.action_type.value)
        if handler is None:
            logger.warning("Unsupported action type: %s", action.action_type)
            return ExecutionResult(
                success=False,
                action_id=action_id,
                message=f"Unsupported action type: {action.action_type}",
                result={
                    "operation": action.action_type.value,
                    "target": action.target,
                    "error": f"Unsupported action type: {action.action_type}",
                },
            )

        try:
            result = handler(action, db_session)
        except Exception as exc:
            logger.error("Executor error on %s %s: %s", action.action_type.value, action.target, exc)
            return ExecutionResult(
                success=False,
                action_id=action_id,
                message=f"Execution failed: {exc}",
                result={
                    "operation": action.action_type.value,
                    "target": action.target,
                    "error": str(exc),
                },
            )
        return ExecutionResult(
            success=True,
            action_id=action_id,
            message="Action executed successfully",
            result=result,
        )

    def _read(self, action: AgentActionCreate, db: Session) -> dict[str, Any]:
        filters = self._build_filters(action)
        query = select(DemoUser)
        for col, val in filters.items():
            query = query.where(getattr(DemoUser, col) == val)

        rows = db.execute(query).scalars().all()
        if not rows:
            return {
                "operation": ActionType.READ.value,
                "target": action.target,
                "found": False,
                "result": None,
            }

        if len(rows) > 1:
            logger.warning(
                "READ matched %d rows on target %s with filters %s; returning first",
                len(rows), action.target, filters,
            )

        user = rows[0]
        return {
            "operation": ActionType.READ.value,
            "target": action.target,
            "found": True,
            "result": {
                "user_id": user.user_id,
                "name": user.name,
                "email": user.email,
                "department": user.department,
                "active": user.active,
            },
        }

    def _update(self, action: AgentActionCreate, db: Session) -> dict[str, Any]:
        filters, set_values = self._build_update_parts(action)

        if not set_values:
            return {
                "operation": ActionType.UPDATE.value,
                "target": action.target,
                "updated": 0,
                "message": "No updatable fields in parameters",
            }

        if not filters:
            return {
                "operation": ActionType.UPDATE.value,
                "target": action.target,
                "updated": 0,
                "message": "No filter criteria specified; refusing unsafe bulk update",
            }

        stmt = update(DemoUser)
        for key, val in filters.items():
            stmt = stmt.where(getattr(DemoUser, key) == val)
        stmt = stmt.values(**set_values)
        result = db.execute(stmt)
        db.flush()

        updated_user = None
        if filters:
            query = select(DemoUser)
            for col, val in filters.items():
                query = query.where(getattr(DemoUser, col) == val)
            updated_user = db.execute(query).scalars().first()

        return {
            "operation": ActionType.UPDATE.value,
            "target": action.target,
            "updated": result.rowcount,
            "filters": filters,
            "set_values": set_values,
            "result": {
                "user_id": updated_user.user_id,
                "department": updated_user.department,
                "name": updated_user.name,
            } if updated_user else None,
        }

    def _delete(self, action: AgentActionCreate, db: Session) -> dict[str, Any]:
        filters = self._build_filters(action)
        if not filters:
            return {
                "operation": ActionType.DELETE.value,
                "target": action.target,
                "deleted": 0,
                "message": "No filter criteria specified",
            }

        stmt = delete(DemoUser)
        for key, val in filters.items():
            stmt = stmt.where(getattr(DemoUser, key) == val)
        result = db.execute(stmt)
        db.flush()

        return {
            "operation": ActionType.DELETE.value,
            "target": action.target,
            "deleted": result.rowcount,
            "filters": filters,
        }

    def _bulk_delete(self, action: AgentActionCreate, db: Session) -> dict[str, Any]:
        filters = self._build_filters(action)
        if not filters:
            return {
                "operation": ActionType.BULK_DELETE.value,
                "target": action.target,
                "deleted": 0,
                "message": "No filter criteria specified; refusing unsafe bulk delete",
            }

        stmt = delete(DemoUser)
        for key, val in filters.items():
            stmt = stmt.where(getattr(DemoUser, key) == val)

        result = db.execute(stmt)
        db.flush()

        remaining = db.execute(
            text("SELECT COUNT(*) FROM demo_users")
        ).scalar() or 0

        return {
            "operation": ActionType.BULK_DELETE.value,
            "target": action.target,
            "deleted": result.rowcount,
            "filters": filters,
            "remaining_records": remaining,
        }

    def _build_filters(self, action: AgentActionCreate) -> dict[str, Any]:
        skip_keys = {"record_count", "regulatory_category", "set_values"}
        filters: dict[str, Any] = {}
        for key, value in action.parameters.items():
            if key in skip_keys:
                continue
            if key in DEMO_USER_COLUMNS and isinstance(value, (str, int, float, bool)):
                filters[key] = value
        return filters

    def _build_update_parts(self, action: AgentActionCreate) -> tuple[dict[str, Any], dict[str, Any]]:
        skip_keys = {"record_count", "regulatory_category"}
        filters: dict[str, Any] = {}
        set_values: dict[str, Any] = {}

        explicit_set = action.parameters.get("set_values")
        if isinstance(explicit_set, dict):
            for key, value in explicit_set.items():
                if key in DEMO_USER_COLUMNS and isinstance(value, (str, int, float, bool)):
                    set_values[key] = value

        for key, value in action.parameters.items():
            if key in skip_keys or key == "set_values":
                continue
            if key not in DEMO_USER_COLUMNS:
                continue
            if not isinstance(value, (str, int, float, bool)):
                continue
            if key in FILTER_KEYS:
                filters[key] = value
            elif key not in set_values:
                set_values[key] = value

        return filters, set_values
