import json
import logging

from google import genai
from google.genai import types
from pydantic import ValidationError

from app.config import get_settings
from app.schemas.agent_action import AgentActionCreate

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are an action planner for a governed database system. "
    "Given a natural-language request, produce a structured action. "
    "Choose the most appropriate action_type from: READ, UPDATE, DELETE, BULK_DELETE. "
    "Set target to the database table or entity being acted upon. "
    "Set confidence to a float between 0 and 1 representing how confident you are. "
    "Always include record_count (estimated number of records affected) and "
    "regulatory_category (one of: GENERAL, INTERNAL, FINANCIAL, PII, HEALTHCARE, LEGAL, UNKNOWN) "
    "in parameters.\n\n"
    "PARAMETER FORMAT BY ACTION TYPE:\n\n"
    "READ: Include identifying fields as top-level parameter keys. Example:\n"
    '{"user_id": 101, "record_count": 1, "regulatory_category": "PII"}\n\n'
    "UPDATE: Include filter fields (like user_id) as top-level keys. "
    "Put the fields to modify inside a 'set_values' object. Example:\n"
    '{"user_id": 102, "set_values": {"name": "Arun Kumar"}, "record_count": 1, "regulatory_category": "PII"}\n\n'
    "DELETE: Include filter fields as top-level keys. Example:\n"
    '{"user_id": 103, "record_count": 1, "regulatory_category": "PII"}\n\n'
    "BULK_DELETE: Include filter criteria as top-level keys. Example:\n"
    '{"active": false, "record_count": 100, "regulatory_category": "INTERNAL"}\n\n'
    "Do NOT execute any action. Only propose it."
)


class GeminiClientError(Exception):
    pass


class GeminiClient:
    def __init__(self) -> None:
        settings = get_settings()
        self._model = settings.gemini_model
        if not settings.llm_api_key:
            raise GeminiClientError(
                "GEMINI_API_KEY is not configured. "
                "Set the GEMINI_API_KEY environment variable."
            )
        self._client = genai.Client(api_key=settings.llm_api_key)

    def parse_action(self, message: str) -> AgentActionCreate:
        if not message or not message.strip():
            raise GeminiClientError("Message must not be empty.")

        schema = AgentActionCreate.model_json_schema()

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.0,
            response_mime_type="application/json",
            response_json_schema=schema,
        )

        try:
            response = self._client.models.generate_content(
                model=self._model,
                contents=message,
                config=config,
            )
        except Exception as exc:
            raise GeminiClientError(f"Gemini API call failed: {exc}") from exc

        raw_text = response.text
        if raw_text is None:
            raise GeminiClientError("Gemini returned an empty response.")

        try:
            raw_json = json.loads(raw_text)
        except (json.JSONDecodeError, TypeError) as exc:
            raise GeminiClientError(
                f"Gemini returned invalid JSON: {exc}"
            ) from exc

        try:
            action = AgentActionCreate.model_validate(raw_json)
        except ValidationError as exc:
            raise GeminiClientError(
                f"Gemini response failed validation: {exc}"
            ) from exc

        return action
