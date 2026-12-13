import enum
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, DateTime, Enum, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now
from app.models.organization import OrgScoped

if TYPE_CHECKING:
    from app.models.requisition import Requisition
    from app.models.user import User



class ConfidenceBand(enum.StrEnum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class RecommendationState(enum.StrEnum):
    READY = "READY"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    INSUFFICIENT_DATA = "INSUFFICIENT_DATA"


class AgentKind(enum.StrEnum):
    """Mirrors frontend/types/ai.ts `AgentKind` and the agents in
    backend/app/ai/agents/*.py; see docs/architecture/ai-interaction-layer.md
    for why this list must not drift between the two."""

    REQUIREMENT_AGENT = "REQUIREMENT_AGENT"
    SUPPLIER_INTELLIGENCE_AGENT = "SUPPLIER_INTELLIGENCE_AGENT"
    COMMUNICATION_AGENT = "COMMUNICATION_AGENT"
    QUOTE_INTELLIGENCE_AGENT = "QUOTE_INTELLIGENCE_AGENT"
    PROCUREMENT_ANALYST = "PROCUREMENT_ANALYST"
    RISK_AGENT = "RISK_AGENT"
    NEGOTIATION_AGENT = "NEGOTIATION_AGENT"


class AgentRunStatus(enum.StrEnum):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    ANALYZING = "ANALYZING"
    WAITING_FOR_EXTERNAL_EVENT = "WAITING_FOR_EXTERNAL_EVENT"
    WAITING_FOR_REVIEW = "WAITING_FOR_REVIEW"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AIRunStatus(enum.StrEnum):
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class AIRun(OrgScoped, Base):
    """
    Audit header for one execution of the procurement agent pipeline.

    Every agent step (`AgentRun`) and the recommendation a successful run
    produces point back here, so an auditor can answer "which model, graph
    and prompt version produced this recommendation, and did it succeed?"
    from the database alone.
    """

    __tablename__ = "ai_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), index=True)
    thread_id: Mapped[str] = mapped_column(String(200))
    status: Mapped[AIRunStatus] = mapped_column(Enum(AIRunStatus), default=AIRunStatus.RUNNING)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    graph_version: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(100))
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The signed-in user who started the run. Empty for runs from before sign-in.
    triggered_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    requisition: Mapped["Requisition"] = relationship()
    agent_runs: Mapped[list["AgentRun"]] = relationship(back_populates="run")
    triggered_by: Mapped["User | None"] = relationship()


class AIRecommendation(OrgScoped, Base):
    """
    One recommendation per requisition (`uselist=False` on the Requisition
    side): a PR is re-analyzed in place rather than accumulating a history
    of recommendations. Rows written by a live AI run carry `run_id`; rows
    without one are seed data. Recommendation history (e.g. "confidence
    changed from 88% to 93% after new quote data") would be a schema change
    here, not a frontend one.
    """

    __tablename__ = "ai_recommendations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), unique=True, index=True)
    supplier_id: Mapped[str] = mapped_column(ForeignKey("suppliers.id"))

    confidence: Mapped[float] = mapped_column(Float)
    confidence_band: Mapped[ConfidenceBand] = mapped_column(Enum(ConfidenceBand))
    recommendation_state: Mapped[RecommendationState] = mapped_column(Enum(RecommendationState))
    overall_score: Mapped[float] = mapped_column(Float)

    # ScoreDimension dict, RiskFlag[], EvidenceReference[], PolicyCheck[],
    # alternatives[] — every one a nested-object array with no SQL query
    # into individual sub-fields today; see the JSON-column rationale in
    # models/supplier.py.
    dimensions: Mapped[dict] = mapped_column(JSON)
    reasons: Mapped[list[str]] = mapped_column(JSON, default=list)
    trade_off: Mapped[str | None] = mapped_column(Text, nullable=True)
    risks: Mapped[list[dict]] = mapped_column(JSON, default=list)
    evidence: Mapped[list[dict]] = mapped_column(JSON, default=list)
    policy_checks: Mapped[list[dict]] = mapped_column(JSON, default=list)
    alternatives: Mapped[list[dict]] = mapped_column(JSON, default=list)

    run_id: Mapped[str | None] = mapped_column(ForeignKey("ai_runs.id"), nullable=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)

    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    requisition: Mapped["Requisition"] = relationship(back_populates="ai_recommendation")


class AgentRun(OrgScoped, Base):
    __tablename__ = "agent_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    requisition_id: Mapped[str] = mapped_column(ForeignKey("requisitions.id"), index=True)

    agent: Mapped[AgentKind] = mapped_column(Enum(AgentKind))
    label: Mapped[str] = mapped_column(String(100))
    status: Mapped[AgentRunStatus] = mapped_column(Enum(AgentRunStatus), default=AgentRunStatus.QUEUED)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    output_href: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Null for seed data; set for every step recorded from a live AI run.
    run_id: Mapped[str | None] = mapped_column(ForeignKey("ai_runs.id"), nullable=True, index=True)
    model: Mapped[str | None] = mapped_column(String(200), nullable=True)

    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    requisition: Mapped["Requisition"] = relationship(back_populates="agent_runs")
    run: Mapped["AIRun | None"] = relationship(back_populates="agent_runs")
