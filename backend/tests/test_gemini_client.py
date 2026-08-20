import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from app.schemas.agent_action import ActionType
from app.services.gemini_client import GeminiClient, GeminiClientError


def _make_gemini_response(text: str) -> MagicMock:
    response = MagicMock()
    response.text = text
    return response


def _make_client() -> GeminiClient:
    with patch("app.services.gemini_client.get_settings") as mock_settings:
        mock_settings.return_value.llm_api_key = "test-key"
        mock_settings.return_value.gemini_model = "gemini-3-flash-preview"
        return GeminiClient()


def _mock_generate(response_text: str) -> MagicMock:
    client = _make_client()
    client._client.models.generate_content = MagicMock(
        return_value=_make_gemini_response(response_text)
    )
    return client


READ_ACTION_JSON = json.dumps(
    {
        "action_type": "READ",
        "description": "Read the department of user 101",
        "target": "users",
        "parameters": {
            "user_id": 101,
            "record_count": 0,
            "regulatory_category": "GENERAL",
        },
        "confidence": 0.95,
    }
)

UPDATE_ACTION_JSON = json.dumps(
    {
        "action_type": "UPDATE",
        "description": "Change user 101 department to AI",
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

BULK_DELETE_ACTION_JSON = json.dumps(
    {
        "action_type": "BULK_DELETE",
        "description": "Delete all inactive users",
        "target": "users",
        "parameters": {
            "record_count": 5000,
            "regulatory_category": "GENERAL",
        },
        "confidence": 0.85,
    }
)


class TestGeminiClientParseAction:
    def test_read_action(self) -> None:
        client = _mock_generate(READ_ACTION_JSON)

        action = client.parse_action("Read the department of user 101")

        assert action.action_type == ActionType.READ
        assert action.target == "users"
        assert action.parameters["user_id"] == 101
        assert action.confidence == 0.95

    def test_update_action(self) -> None:
        client = _mock_generate(UPDATE_ACTION_JSON)

        action = client.parse_action("Change user 101 department to AI")

        assert action.action_type == ActionType.UPDATE
        assert action.parameters["user_id"] == 101
        assert action.parameters["department"] == "AI"
        assert action.confidence == 0.90

    def test_bulk_delete_action(self) -> None:
        client = _mock_generate(BULK_DELETE_ACTION_JSON)

        action = client.parse_action("Delete all inactive users")

        assert action.action_type == ActionType.BULK_DELETE
        assert action.parameters["record_count"] == 5000
        assert action.confidence == 0.85

    def test_malformed_json_raises_error(self) -> None:
        client = _mock_generate("not valid json {{{")

        with pytest.raises(GeminiClientError, match="invalid JSON"):
            client.parse_action("Do something")

    def test_missing_required_fields_raises_validation_error(self) -> None:
        incomplete_json = json.dumps({"action_type": "READ"})
        client = _mock_generate(incomplete_json)

        with pytest.raises(GeminiClientError, match="validation"):
            client.parse_action("Do something")

    def test_invalid_action_type_raises_validation_error(self) -> None:
        invalid_json = json.dumps(
            {
                "action_type": "ARCHIVE",
                "description": "Archive users",
                "target": "users",
                "parameters": {},
            }
        )
        client = _mock_generate(invalid_json)

        with pytest.raises(GeminiClientError, match="validation"):
            client.parse_action("Archive users")

    def test_api_failure_raises_error(self) -> None:
        client = _make_client()
        client._client.models.generate_content = MagicMock(
            side_effect=RuntimeError("API quota exceeded")
        )

        with pytest.raises(GeminiClientError, match="Gemini API call failed"):
            client.parse_action("Do something")

    def test_empty_response_raises_error(self) -> None:
        response = MagicMock()
        response.text = None
        client = _make_client()
        client._client.models.generate_content = MagicMock(return_value=response)

        with pytest.raises(GeminiClientError, match="empty response"):
            client.parse_action("Do something")

    def test_empty_message_raises_error(self) -> None:
        client = _make_client()

        with pytest.raises(GeminiClientError, match="must not be empty"):
            client.parse_action("")

    def test_whitespace_only_message_raises_error(self) -> None:
        client = _make_client()

        with pytest.raises(GeminiClientError, match="must not be empty"):
            client.parse_action("   ")

    def test_missing_api_key_raises_error(self) -> None:
        with patch("app.services.gemini_client.get_settings") as mock_settings:
            mock_settings.return_value.llm_api_key = None
            with pytest.raises(GeminiClientError, match="GEMINI_API_KEY is not configured"):
                GeminiClient()

    def test_client_calls_correct_model(self) -> None:
        client = _mock_generate(READ_ACTION_JSON)

        client.parse_action("Read something")

        client._client.models.generate_content.assert_called_once()
        call_kwargs = client._client.models.generate_content.call_args
        assert call_kwargs.kwargs["model"] == "gemini-3-flash-preview"

    def test_action_is_valid_agent_action_create(self) -> None:
        from app.schemas.agent_action import AgentActionCreate

        client = _mock_generate(READ_ACTION_JSON)

        action = client.parse_action("Read user 101")

        validated = AgentActionCreate.model_validate(action.model_dump())
        assert validated.action_type == action.action_type
        assert validated.target == action.target

    def test_no_fallback_action_when_api_unavailable(self) -> None:
        client = _make_client()
        client._client.models.generate_content = MagicMock(
            side_effect=RuntimeError("Connection refused")
        )

        with pytest.raises(GeminiClientError, match="Gemini API call failed"):
            client.parse_action("Read user 101")

        client._client.models.generate_content.assert_called_once()

    def test_no_fallback_action_when_api_returns_garbage(self) -> None:
        client = _make_client()
        client._client.models.generate_content = MagicMock(
            return_value=_make_gemini_response("<html>503 Service Unavailable</html>")
        )

        with pytest.raises(GeminiClientError, match="invalid JSON"):
            client.parse_action("Read user 101")

    def test_missing_api_key_does_not_generate_action(self) -> None:
        with patch("app.services.gemini_client.get_settings") as mock_settings:
            mock_settings.return_value.llm_api_key = None
            with pytest.raises(GeminiClientError, match="GEMINI_API_KEY is not configured"):
                GeminiClient()

    def test_no_fake_action_on_network_error(self) -> None:
        client = _make_client()
        client._client.models.generate_content = MagicMock(
            side_effect=ConnectionError("Network unreachable")
        )

        with pytest.raises(GeminiClientError, match="Gemini API call failed"):
            client.parse_action("Read user 101")
