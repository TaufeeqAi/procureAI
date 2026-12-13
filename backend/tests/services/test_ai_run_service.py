"""Persistence of live AI runs: run header, agent steps, recommendation."""

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ai_recommendation import AgentRun, AIRecommendation, AIRun, AIRunStatus
from app.models.requisition import Requisition
from app.services import ai_run_service
from app.services.intelligence_service import build_procurement_truth
from tests.factories import PR_ID, PR_NUMBER, activity_event, make_recommendation, seed_sourcing_scenario


async def _start(db: AsyncSession, run_id: str) -> None:
    await ai_run_service.start_ai_run(
        db,
        run_id=run_id,
        requisition_id=PR_ID,
        thread_id=f"thread-{run_id}",
        graph_version="graph.test",
        prompt_version="prompts.test",
    )


async def test_completed_run_records_header_steps_and_recommendation(db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await _start(db_session, "airun-ok")

    await ai_run_service.finish_ai_run(
        db_session,
        run_id="airun-ok",
        requisition_id=PR_ID,
        status="completed",
        activity=[
            activity_event("requirement_agent", "started"),
            activity_event("requirement_agent", "complete", model="gemini-test"),
            activity_event("procurement_analyst", "started"),
            activity_event("procurement_analyst", "complete", model="groq-test"),
        ],
        recommendation=make_recommendation(),
    )

    run = await db_session.get(AIRun, "airun-ok")
    assert run.status == AIRunStatus.COMPLETED
    assert run.model == "gemini-test, groq-test"
    assert run.completed_at is not None

    steps = (await db_session.execute(select(AgentRun).where(AgentRun.run_id == "airun-ok"))).scalars().all()
    assert {step.agent.value for step in steps} == {"REQUIREMENT_AGENT", "PROCUREMENT_ANALYST"}
    assert {step.model for step in steps} == {"gemini-test", "groq-test"}

    stored = await ai_run_service.get_live_recommendation(db_session, PR_ID)
    assert stored is not None and stored.run_id == "airun-ok"
    assert stored.reasons == ["Grounded AI reason."]
    assert (await db_session.get(Requisition, PR_ID)).has_been_analyzed is True


async def test_failed_run_marks_unfinished_steps_failed_and_stores_no_recommendation(db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    await _start(db_session, "airun-fail")

    await ai_run_service.finish_ai_run(
        db_session,
        run_id="airun-fail",
        requisition_id=PR_ID,
        status="failed",
        activity=[
            activity_event("requirement_agent", "complete", model="gemini-test"),
            activity_event("supplier_agent", "started"),
        ],
        error_code="ai_execution_failed",
        error_message="Supplier Agent timed out.",
    )

    run = await db_session.get(AIRun, "airun-fail")
    assert run.status == AIRunStatus.FAILED
    assert run.error_message == "Supplier Agent timed out."

    steps = {
        step.agent.value: step
        for step in (await db_session.execute(select(AgentRun).where(AgentRun.run_id == "airun-fail"))).scalars()
    }
    assert steps["REQUIREMENT_AGENT"].status.value == "COMPLETED"
    assert steps["SUPPLIER_INTELLIGENCE_AGENT"].status.value == "FAILED"
    assert (await db_session.execute(select(AIRecommendation))).scalars().first() is None


async def test_activity_feed_lists_live_runs_only(client: AsyncClient, db_session: AsyncSession):
    await seed_sourcing_scenario(db_session)
    # A seed-style step with no run_id must not appear in the feed.
    db_session.add(
        AgentRun(id="seeded-step", requisition_id=PR_ID, agent="RISK_AGENT", label="Seeded", status="COMPLETED")
    )
    await db_session.commit()
    await _start(db_session, "airun-feed")
    await ai_run_service.finish_ai_run(
        db_session,
        run_id="airun-feed",
        requisition_id=PR_ID,
        status="completed",
        activity=[activity_event("risk_agent", "complete", model="gemini-test", label="Risk Assistant")],
    )

    body = (await client.get("/api/v1/ai/activity")).json()

    assert body["total"] == 1
    item = body["activities"][0]
    assert item["run_id"] == "airun-feed"
    assert item["pr_number"] == PR_NUMBER
    assert item["agent"] == "risk_agent"
    assert item["status"] == "complete"
    assert item["model"] == "gemini-test"
    assert item["triggered_by_name"] is None  # started outside a signed-in request


async def test_decision_serves_the_live_ai_recommendation_while_it_matches_the_engine(
    client: AsyncClient, db_session: AsyncSession
):
    await seed_sourcing_scenario(db_session)
    truth = await build_procurement_truth(db_session, PR_NUMBER)
    await _start(db_session, "airun-decision")
    await ai_run_service.finish_ai_run(
        db_session,
        run_id="airun-decision",
        requisition_id=PR_ID,
        status="completed",
        activity=[activity_event("procurement_analyst", "complete", model="gemini-test")],
        recommendation=make_recommendation(
            overall_score=truth.recommendation.overall_score, reasons=["Explained by the analyst agent."]
        ),
    )

    body = (await client.get(f"/api/v1/requisitions/{PR_NUMBER}/decision")).json()

    assert body["supplierId"] == "sup-a"
    assert body["reasons"] == ["Explained by the analyst agent."]


async def test_decision_falls_back_to_deterministic_when_the_stored_run_is_stale(
    client: AsyncClient, db_session: AsyncSession
):
    await seed_sourcing_scenario(db_session)
    await _start(db_session, "airun-stale")
    await ai_run_service.finish_ai_run(
        db_session,
        run_id="airun-stale",
        requisition_id=PR_ID,
        status="completed",
        activity=[activity_event("procurement_analyst", "complete", model="gemini-test")],
        recommendation=make_recommendation(overall_score=12.0, reasons=["Outdated explanation."]),
    )

    body = (await client.get(f"/api/v1/requisitions/{PR_NUMBER}/decision")).json()

    assert body["reasons"] != ["Outdated explanation."]
    assert body["reasons"][0].startswith("Deterministic score")
