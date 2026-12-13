"""Persistence for live AI runs.

Every execution of the agent pipeline is recorded as an `AIRun` header,
one `AgentRun` row per agent step, and — when the run succeeds — the
requisition's `AIRecommendation`. Seed data never carries a `run_id`, which
is how read paths tell a live AI result apart from demonstration rows.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_recommendation import (
    AgentKind,
    AgentRunStatus,
    AIRecommendation,
    AIRun,
    AIRunStatus,
)
from app.models.ai_recommendation import AgentRun as AgentRunModel
from app.models.requisition import Requisition
from app.models.user import User
from app.schemas.ai import ProcurementRecommendation

AGENT_KIND_BY_NAME: dict[str, AgentKind] = {
    "requirement_agent": AgentKind.REQUIREMENT_AGENT,
    "supplier_agent": AgentKind.SUPPLIER_INTELLIGENCE_AGENT,
    "quote_agent": AgentKind.QUOTE_INTELLIGENCE_AGENT,
    "risk_agent": AgentKind.RISK_AGENT,
    "negotiation_agent": AgentKind.NEGOTIATION_AGENT,
    "procurement_analyst": AgentKind.PROCUREMENT_ANALYST,
}
AGENT_NAME_BY_KIND: dict[str, str] = {kind.value: name for name, kind in AGENT_KIND_BY_NAME.items()}


def _now() -> datetime:
    return datetime.now(UTC)


def _parse_timestamp(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return _now()


def models_used(activity: Iterable[dict[str, Any]]) -> str | None:
    """Distinct models that produced completed agent outputs, in order.

    Returns e.g. "gemini-flash-latest" when the primary answered every step,
    or "gemini-flash-latest, qwen/qwen3-32b" when some steps fell back.
    """
    seen: list[str] = []
    for item in activity:
        model = item.get("model")
        if item.get("status") == "complete" and model and model not in seen:
            seen.append(model)
    return ", ".join(seen) or None


def _collapse_steps(activity: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Fold started/complete/failed events into one record per agent."""
    steps: dict[str, dict[str, Any]] = {}
    for item in activity:
        name = item.get("agent")
        if name not in AGENT_KIND_BY_NAME:
            continue
        timestamp = _parse_timestamp(item.get("timestamp"))
        step = steps.setdefault(
            name,
            {
                "agent": name,
                "label": item.get("label") or name,
                "status": "started",
                "detail": None,
                "model": None,
                "started_at": timestamp,
                "completed_at": None,
            },
        )
        status = item.get("status")
        if status in {"complete", "failed"}:
            step["status"] = status
            step["detail"] = item.get("detail")
            step["model"] = item.get("model") or step["model"]
            step["completed_at"] = timestamp
    return list(steps.values())


async def start_ai_run(
    db: AsyncSession,
    *,
    run_id: str,
    requisition_id: str,
    thread_id: str,
    graph_version: str,
    prompt_version: str,
    triggered_by_id: str | None = None,
) -> None:
    db.add(
        AIRun(
            id=run_id,
            requisition_id=requisition_id,
            thread_id=thread_id,
            status=AIRunStatus.RUNNING,
            graph_version=graph_version,
            prompt_version=prompt_version,
            started_at=_now(),
            triggered_by_id=triggered_by_id,
        )
    )
    await db.commit()


async def finish_ai_run(
    db: AsyncSession,
    *,
    run_id: str,
    requisition_id: str,
    status: Literal["completed", "failed"],
    activity: list[dict[str, Any]],
    recommendation: ProcurementRecommendation | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
) -> None:
    """Close the run header, record each agent step, and store the
    recommendation of a successful run on the requisition."""
    completed_at = _now()
    model = models_used(activity)

    run = await db.get(AIRun, run_id)
    if run is not None:
        run.status = AIRunStatus.COMPLETED if status == "completed" else AIRunStatus.FAILED
        run.model = model
        run.error_code = error_code
        run.error_message = error_message
        run.completed_at = completed_at

    for step in _collapse_steps(activity):
        succeeded = step["status"] == "complete"
        db.add(
            AgentRunModel(
                id=str(uuid4()),
                requisition_id=requisition_id,
                agent=AGENT_KIND_BY_NAME[step["agent"]],
                label=step["label"],
                status=AgentRunStatus.COMPLETED if succeeded else AgentRunStatus.FAILED,
                summary=step["detail"] or "Did not complete before the run ended.",
                run_id=run_id,
                model=step["model"],
                started_at=step["started_at"],
                completed_at=step["completed_at"] or completed_at,
            )
        )

    if status == "completed" and recommendation is not None:
        await _store_recommendation(
            db, run_id=run_id, requisition_id=requisition_id, model=model, recommendation=recommendation
        )

    await db.commit()


async def _store_recommendation(
    db: AsyncSession,
    *,
    run_id: str,
    requisition_id: str,
    model: str | None,
    recommendation: ProcurementRecommendation,
) -> None:
    data = recommendation.model_dump(mode="json")
    row = (
        await db.execute(select(AIRecommendation).where(AIRecommendation.requisition_id == requisition_id))
    ).scalar_one_or_none()
    if row is None:
        row = AIRecommendation(id=str(uuid4()), requisition_id=requisition_id)
        db.add(row)

    row.supplier_id = recommendation.supplier_id
    row.confidence = recommendation.confidence
    row.confidence_band = recommendation.confidence_band
    row.recommendation_state = recommendation.recommendation_state
    row.overall_score = recommendation.overall_score
    row.dimensions = data["dimensions"]
    row.reasons = data["reasons"]
    row.trade_off = data["trade_off"]
    row.risks = data["risks"]
    row.evidence = data["evidence"]
    row.policy_checks = data["policy_checks"]
    row.alternatives = data["alternatives"]
    row.run_id = run_id
    row.model = model
    row.generated_at = _now()

    requisition = await db.get(Requisition, requisition_id)
    if requisition is not None:
        requisition.has_been_analyzed = True


async def get_live_recommendation(db: AsyncSession, requisition_id: str) -> AIRecommendation | None:
    """The recommendation stored by the most recent successful live run, if any."""
    return (
        await db.execute(
            select(AIRecommendation).where(
                AIRecommendation.requisition_id == requisition_id,
                AIRecommendation.run_id.is_not(None),
            )
        )
    ).scalar_one_or_none()


def recommendation_from_row(row: AIRecommendation, *, pr_id: str, supplier_name: str) -> ProcurementRecommendation:
    return ProcurementRecommendation.model_validate(
        {
            "id": row.id,
            "pr_id": pr_id,
            "supplier_id": row.supplier_id,
            "supplier_name": supplier_name,
            "confidence": row.confidence,
            "confidence_band": row.confidence_band,
            "recommendation_state": row.recommendation_state,
            "overall_score": row.overall_score,
            "dimensions": row.dimensions,
            "reasons": row.reasons,
            "trade_off": row.trade_off,
            "risks": row.risks,
            "evidence": row.evidence,
            "policy_checks": row.policy_checks,
            "alternatives": row.alternatives,
            "generated_at": row.generated_at,
        }
    )


async def list_recent_activity(db: AsyncSession, *, limit: int, days: int) -> list[dict[str, Any]]:
    """Agent steps recorded by live runs, newest first (seed rows excluded)."""
    cutoff = _now() - timedelta(days=days)
    rows = (
        await db.execute(
            select(AgentRunModel, Requisition.pr_number, User.name)
            .join(Requisition, Requisition.id == AgentRunModel.requisition_id)
            .join(AIRun, AIRun.id == AgentRunModel.run_id)
            .outerjoin(User, User.id == AIRun.triggered_by_id)
            .where(AgentRunModel.run_id.is_not(None), AgentRunModel.started_at >= cutoff)
            .order_by(desc(AgentRunModel.started_at))
            .limit(limit)
        )
    ).all()

    activities: list[dict[str, Any]] = []
    for step, pr_number, triggered_by_name in rows:
        kind = step.agent.value if hasattr(step.agent, "value") else str(step.agent)
        activities.append(
            {
                "id": step.id,
                "run_id": step.run_id,
                "pr_number": pr_number,
                "agent": AGENT_NAME_BY_KIND.get(kind, kind.lower()),
                "label": step.label,
                "status": "complete" if step.status == AgentRunStatus.COMPLETED else "failed",
                "detail": step.summary or "",
                "model": step.model,
                "triggered_by_name": triggered_by_name,
                "timestamp": (step.completed_at or step.started_at).isoformat(),
            }
        )
    return activities
