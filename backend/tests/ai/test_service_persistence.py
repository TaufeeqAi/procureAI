"""End to end through POST /ai/procurement/{pr}: the real service and
persistence, with the LangGraph pipeline replaced by a scripted stream."""

from contextlib import asynccontextmanager

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import app.ai.service as service_module
from app.ai.config import AISettings, Settings
from app.models.ai_recommendation import AgentRun, AIRun, AIRunStatus
from tests.conftest import OWNER
from tests.factories import PR_NUMBER, activity_event, seed_sourcing_scenario

TEST_SETTINGS = Settings(
    groq_api_key="groq-key",
    gemini_api_key="gemini-key",
    gemini_model="gemini-test",
    langsmith_api_key=None,
    langsmith_tracing=False,
    langgraph_checkpoint_enabled=False,
    langgraph_checkpoint_setup_required=False,
    sync_database_url="sqlite://",
    ai_ux_stream_heartbeat_seconds=5.0,
    ai=AISettings(
        model="groq-test",
        temperature=0,
        max_tokens=64,
        timeout_seconds=5,
        max_retries=0,
        max_agent_attempts=1,
        graph_version="graph.test",
        prompt_version="prompts.test",
    ),
)


class ScriptedGraph:
    def __init__(self, chunks):
        self.chunks = chunks

    async def astream(self, *_args, **_kwargs):
        for chunk in self.chunks:
            yield chunk


def _chunks(winner: str) -> list[dict]:
    started = activity_event("procurement_analyst", "started")
    complete = activity_event("procurement_analyst", "complete", model="groq-test")
    final = {
        "supplier_id": winner,
        "decision_summary": "Alpha Precision offers the best combined value.",
        "reasons": ["Strongest quality and delivery history."],
        "trade_off": None,
        "suggested_actions": [],
        "confidence": 0.9,
        "evidence_ids": [f"ev-{PR_NUMBER}-requisition"],
    }
    return [
        {"type": "custom", "data": {"kind": "activity", "activity": started}},
        {"type": "custom", "data": {"kind": "activity", "activity": complete}},
        {"type": "updates", "data": {"analyst": {"final_analysis": final, "activity": [complete]}}},
    ]


@pytest.fixture
def scripted_pipeline(monkeypatch):
    @asynccontextmanager
    async def no_checkpointer(_config):
        yield None

    def install(chunks):
        monkeypatch.setattr(service_module, "get_ai_settings", lambda: TEST_SETTINGS)
        monkeypatch.setattr(service_module, "checkpoint_context", no_checkpointer)
        monkeypatch.setattr(service_module, "build_procurement_graph", lambda **_kwargs: ScriptedGraph(chunks))

    return install


async def test_completed_run_is_persisted_and_credits_the_answering_model(
    client: AsyncClient, db_session: AsyncSession, scripted_pipeline
):
    await seed_sourcing_scenario(db_session)
    scripted_pipeline(_chunks(winner="sup-a"))

    response = await client.post(f"/api/v1/ai/procurement/{PR_NUMBER}")

    assert response.status_code == 200
    body = response.json()
    # The fallback answered, so the run must not claim the primary model.
    assert body["model"] == "groq-test"
    assert body["recommendation"]["reasons"] == ["Strongest quality and delivery history."]

    run = await db_session.get(AIRun, body["runId"])
    assert run.status == AIRunStatus.COMPLETED
    assert run.model == "groq-test"
    assert run.triggered_by_id == OWNER.user_id
    steps = (await db_session.execute(select(AgentRun).where(AgentRun.run_id == body["runId"]))).scalars().all()
    assert [step.agent.value for step in steps] == ["PROCUREMENT_ANALYST"]

    decision = (await client.get(f"/api/v1/requisitions/{PR_NUMBER}/decision")).json()
    assert decision["reasons"] == ["Strongest quality and delivery history."]

    activity = (await client.get("/api/v1/ai/activity")).json()["activities"]
    assert {item["triggered_by_name"] for item in activity} == {OWNER.name}


async def test_run_rejected_by_validation_is_persisted_as_failed(
    client: AsyncClient, db_session: AsyncSession, scripted_pipeline
):
    await seed_sourcing_scenario(db_session)
    # The analyst contradicts the deterministic winner (sup-a).
    scripted_pipeline(_chunks(winner="sup-b"))

    response = await client.post(f"/api/v1/ai/procurement/{PR_NUMBER}")

    assert response.status_code == 400
    assert "deterministic winner" in response.json()["message"]
    run = (await db_session.execute(select(AIRun))).scalars().one()
    assert run.status == AIRunStatus.FAILED
    assert "deterministic winner" in (run.error_message or "")



async def test_a_conversation_from_elsewhere_cannot_be_continued(
    client: AsyncClient, db_session: AsyncSession, scripted_pipeline
):
    await seed_sourcing_scenario(db_session)
    scripted_pipeline(_chunks(winner="sup-a"))
    # A thread ID that no run on this requisition, in this company, started.
    for path, body in [
        (f"/api/v1/ai/procurement/{PR_NUMBER}/ask", {"question": "Why?", "thread_id": "pr-other-company-thread"}),
        (f"/api/v1/ai/procurement/{PR_NUMBER}/stream", {"thread_id": "pr-other-company-thread"}),
    ]:
        response = await client.post(path, json=body)
        if path.endswith("/ask"):
            assert response.status_code == 404
            assert response.json()["code"] == "thread_not_found"
        else:
            assert "thread_not_found" in response.text
