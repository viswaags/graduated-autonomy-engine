import uuid
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.agent_action import AgentActionModel


class AuditEventType(str, Enum):
    ACTION_ASSESSED = "ACTION_ASSESSED"
    CONFIRMATION_REQUIRED = "CONFIRMATION_REQUIRED"
    CONFIRMATION_APPROVED = "CONFIRMATION_APPROVED"
    CONFIRMATION_REJECTED = "CONFIRMATION_REJECTED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    REVIEW_APPROVED = "REVIEW_APPROVED"
    REVIEW_REJECTED = "REVIEW_REJECTED"
    ACTION_EXECUTED = "ACTION_EXECUTED"


class AuditLogModel(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            "event_type IN ("
            "'ACTION_ASSESSED', "
            "'CONFIRMATION_REQUIRED', "
            "'CONFIRMATION_APPROVED', "
            "'CONFIRMATION_REJECTED', "
            "'REVIEW_REQUIRED', "
            "'REVIEW_APPROVED', "
            "'REVIEW_REJECTED', "
            "'ACTION_EXECUTED'"
            ")",
            name="ck_audit_logs_event_type",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    action_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("agent_actions.id"),
        nullable=False,
        index=True,
    )
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        server_default=func.now(),
    )
    action_type: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(255), nullable=False)
    risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    risk_level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    autonomy_level: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    workflow_status: Mapped[str] = mapped_column(String(64), nullable=False)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_escalated: Mapped[bool] = mapped_column(nullable=False)
    risk_breakdown: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    explanation: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    resolved_properties: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)

    action: Mapped[AgentActionModel] = relationship()
