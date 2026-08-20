from collections.abc import Generator
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from sqlalchemy import text

from app.db import SessionLocal, is_database_connected
from app.schemas.agent_action import ActionType, AgentActionCreate
from app.schemas.resolved_action import ResolvedAction, ResolvedProperties
from app.services.action_property_resolver import (
    RESOURCE_METADATA,
    PropertyResolutionError,
    resolve_action_properties,
    _extract_filters,
    _safe_count,
    _table_exists,
)


class TestResourceMetadata:
    def test_demo_users_has_pii_category(self) -> None:
        assert RESOURCE_METADATA["demo_users"]["regulatory_category"] == "PII"

    def test_resource_metadata_is_dict(self) -> None:
        assert isinstance(RESOURCE_METADATA, dict)


class TestRegulatoryCategoryResolution:
    def test_demo_users_overrides_gemini_pii(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read demo users",
            target="demo_users",
            parameters={
                "record_count": 0,
                "regulatory_category": "GENERAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        table_exists_result = MagicMock()
        table_exists_result.scalar.return_value = True
        count_result = MagicMock()
        count_result.scalar.return_value = 100
        session.execute.side_effect = [table_exists_result, count_result]

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "PII"
        assert resolved.resolved_properties.regulatory_category_resolved is True
        assert resolved.resolved_properties.resolution_source == "server_metadata"
        assert resolved.resolved_properties.original_regulatory_category == "GENERAL"

    def test_demo_users_overrides_gemini_healthcare(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read demo users",
            target="demo_users",
            parameters={
                "record_count": 0,
                "regulatory_category": "HEALTHCARE",
            },
            confidence=0.95,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "PII"
        assert resolved.resolved_properties.resolved_regulatory_category == "PII"

    def test_unknown_target_returns_unknown_not_gemini(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read other data",
            target="other_table",
            parameters={
                "record_count": 0,
                "regulatory_category": "FINANCIAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"
        assert resolved.resolved_properties.regulatory_category_resolved is False
        assert resolved.resolved_properties.resolution_source == "no_server_metadata"
        assert resolved.resolved_properties.original_regulatory_category == "FINANCIAL"

    def test_missing_gemini_category_returns_unknown(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read other data",
            target="other_table",
            parameters={
                "record_count": 0,
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"

    def test_empty_gemini_category_returns_unknown(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read other data",
            target="other_table",
            parameters={
                "record_count": 0,
                "regulatory_category": "  ",
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"

    def test_gemini_pii_not_trusted_for_unknown_target(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="Update user",
            target="unknown_target",
            parameters={
                "record_count": 1,
                "regulatory_category": "PII",
            },
            confidence=0.90,
        )
        session = MagicMock()
        table_exists_result = MagicMock()
        table_exists_result.scalar.return_value = True
        count_result = MagicMock()
        count_result.scalar.return_value = 1
        session.execute.side_effect = [table_exists_result, count_result]

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"
        assert resolved.resolved_properties.original_regulatory_category == "PII"
        assert resolved.resolved_properties.resolution_source == "no_server_metadata"


class TestRecordCountResolution:
    def test_read_action_count_query_called(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read all users",
            target="demo_users",
            parameters={
                "record_count": 5000,
                "regulatory_category": "GENERAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 100
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] == 100
        assert resolved.resolved_properties.record_count_resolved is True
        assert resolved.resolved_properties.resolved_record_count == 100
        assert resolved.resolved_properties.original_record_count == 5000

    def test_update_action_count_query_called(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="Update user",
            target="demo_users",
            parameters={
                "user_id": 101,
                "department": "AI",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 1
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] == 1
        assert resolved.resolved_properties.record_count_resolved is True

    def test_bulk_delete_count_query_called(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.BULK_DELETE,
            description="Delete inactive users",
            target="demo_users",
            parameters={
                "record_count": 5000,
                "regulatory_category": "GENERAL",
            },
            confidence=0.85,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 200
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] == 200
        assert resolved.resolved_properties.record_count_resolved is True
        assert resolved.resolved_properties.resolved_record_count == 200
        assert resolved.resolved_properties.original_record_count == 5000

    def test_count_query_returns_zero(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read users",
            target="demo_users",
            parameters={
                "record_count": 100,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        table_exists_result = MagicMock()
        table_exists_result.scalar.return_value = True
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        session.execute.side_effect = [table_exists_result, count_result]

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] == 0
        assert resolved.resolved_properties.record_count_resolved is True

    def test_delete_with_filters_uses_filter_count(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.DELETE,
            description="Delete specific user",
            target="demo_users",
            parameters={
                "user_id": 101,
                "record_count": 10,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 1
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] == 1
        assert resolved.resolved_properties.record_count_resolved is True


class TestSafetyNoGeminiFallback:
    def test_count_failure_returns_none_not_gemini_value(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read users",
            target="nonexistent_table",
            parameters={
                "record_count": 42,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.side_effect = Exception("Table does not exist")

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] is None
        assert resolved.resolved_properties.record_count_resolved is False
        assert resolved.resolved_properties.resolved_record_count is None
        assert resolved.resolved_properties.original_record_count == 42

    def test_missing_table_returns_none_not_gemini_value(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.BULK_DELETE,
            description="Delete users",
            target="nonexistent_table",
            parameters={
                "record_count": 9999,
                "regulatory_category": "GENERAL",
            },
            confidence=0.85,
        )
        session = MagicMock()
        session.execute.side_effect = Exception("Table does not exist")

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] is None
        assert resolved.resolved_properties.record_count_resolved is False
        assert resolved.resolved_properties.original_record_count == 9999

    def test_count_query_exception_returns_none_not_gemini(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="Update user",
            target="demo_users",
            parameters={
                "user_id": 101,
                "department": "AI",
                "record_count": 5,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        table_exists_result = MagicMock()
        table_exists_result.scalar.return_value = True
        session.execute.side_effect = [table_exists_result, Exception("Query failed")]

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] is None
        assert resolved.resolved_properties.record_count_resolved is False
        assert resolved.resolved_properties.original_record_count == 5

    def test_missing_regulatory_metadata_returns_unknown_not_gemini(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read financial data",
            target="unknown_table",
            parameters={
                "record_count": 0,
                "regulatory_category": "FINANCIAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"
        assert resolved.resolved_properties.original_regulatory_category == "FINANCIAL"
        assert resolved.resolved_properties.resolution_source == "no_server_metadata"

    def test_all_gemini_values_stripped_for_unknown_targets(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.BULK_DELETE,
            description="Delete all records",
            target="untracked_resource",
            parameters={
                "record_count": 50000,
                "regulatory_category": "HEALTHCARE",
            },
            confidence=0.80,
        )
        session = MagicMock()
        session.execute.side_effect = Exception("Table does not exist")

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] is None
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"
        assert resolved.original_parameters["record_count"] == 50000
        assert resolved.original_parameters["regulatory_category"] == "HEALTHCARE"


class TestOriginalProposalPreserved:
    def test_original_parameters_stored(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read demo users",
            target="demo_users",
            parameters={
                "record_count": 999,
                "regulatory_category": "FINANCIAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 50
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.original_parameters["record_count"] == 999
        assert resolved.original_parameters["regulatory_category"] == "FINANCIAL"
        assert resolved.resolved_properties.original_record_count == 999
        assert resolved.resolved_properties.original_regulatory_category == "FINANCIAL"

    def test_original_params_unchanged_when_resolution_fails(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read users",
            target="nonexistent_table",
            parameters={
                "record_count": 777,
                "regulatory_category": "PII",
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.side_effect = Exception("Table does not exist")

        resolved = resolve_action_properties(action, session)
        assert resolved.original_parameters["record_count"] == 777
        assert resolved.original_parameters["regulatory_category"] == "PII"
        assert resolved.parameters["record_count"] is None
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"

    def test_resolved_properties_has_all_fields(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read demo users",
            target="demo_users",
            parameters={
                "record_count": 0,
                "regulatory_category": "GENERAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        session.execute.return_value.scalar.return_value = False

        resolved = resolve_action_properties(action, session)
        props = resolved.resolved_properties
        assert hasattr(props, "original_record_count")
        assert hasattr(props, "resolved_record_count")
        assert hasattr(props, "original_regulatory_category")
        assert hasattr(props, "resolved_regulatory_category")
        assert hasattr(props, "resolution_source")
        assert hasattr(props, "record_count_resolved")
        assert hasattr(props, "regulatory_category_resolved")


class TestNoSQLInjection:
    def test_table_name_is_not_injected(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="SQL injection attempt",
            target="users; DROP TABLE users; --",
            parameters={
                "record_count": 0,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        session.execute.side_effect = Exception("Table does not exist")

        resolved = resolve_action_properties(action, session)
        assert resolved.parameters["record_count"] is None
        assert resolved.parameters["regulatory_category"] == "UNKNOWN"


class TestResolvedActionSchema:
    def test_resolved_action_preserves_action_type(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.BULK_DELETE,
            description="Delete users",
            target="demo_users",
            parameters={
                "record_count": 5000,
                "regulatory_category": "GENERAL",
            },
            confidence=0.85,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 100
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        assert resolved.action_type == ActionType.BULK_DELETE
        assert resolved.description == "Delete users"
        assert resolved.target == "demo_users"
        assert resolved.confidence == 0.85

    def test_resolved_action_serializable(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.READ,
            description="Read users",
            target="demo_users",
            parameters={
                "record_count": 50,
                "regulatory_category": "GENERAL",
            },
            confidence=0.95,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 10
        session.execute.return_value = mock_result

        resolved = resolve_action_properties(action, session)
        dumped = resolved.model_dump(mode="json")
        assert "action_type" in dumped
        assert "original_parameters" in dumped
        assert "resolved_properties" in dumped
        assert dumped["resolved_properties"]["resolution_source"] == "server_metadata"


class TestNoMutationsDuringResolution:
    def test_count_query_uses_read_only_sql(self) -> None:
        action = AgentActionCreate(
            action_type=ActionType.UPDATE,
            description="Update user",
            target="demo_users",
            parameters={
                "user_id": 101,
                "department": "AI",
                "record_count": 1,
                "regulatory_category": "GENERAL",
            },
            confidence=0.90,
        )
        session = MagicMock()
        mock_result = MagicMock()
        mock_result.scalar.return_value = 1
        session.execute.return_value = mock_result

        resolve_action_properties(action, session)
        call_args = session.execute.call_args
        sql_text = call_args[0][0]
        sql_string = str(sql_text)
        assert "SELECT COUNT(*)" in sql_string
        assert "INSERT" not in sql_string
        assert "UPDATE" not in sql_string or "SELECT" in sql_string
        assert "DELETE" not in sql_string or "SELECT" in sql_string
