"""Agents report the model that actually produced their output."""

import pytest

from app.ai.agents.base import BaseProcurementAgent
from app.ai.config import AISettings
from app.ai.errors import AIExecutionError
from app.ai.runtime import ModelRoute
from app.services.ai_run_service import models_used

SETTINGS = AISettings(
    model="groq-test",
    temperature=0,
    max_tokens=64,
    timeout_seconds=5,
    max_retries=0,
    max_agent_attempts=2,
    graph_version="test",
    prompt_version="test",
)
PRIMARY, FALLBACK = object(), object()


def _agent() -> BaseProcurementAgent:
    # Bypass __init__ so no real model clients are constructed.
    agent = BaseProcurementAgent.__new__(BaseProcurementAgent)
    agent.ai_settings = SETTINGS
    agent.routes = [ModelRoute("gemini-test", PRIMARY), ModelRoute("groq-test", FALLBACK)]
    agent.model_used = None
    return agent


async def test_primary_model_is_recorded_when_it_answers():
    agent = _agent()

    async def call(llm):
        return "answer"

    assert await agent.with_model_fallback(call) == "answer"
    assert agent.model_used == "gemini-test"


async def test_fallback_model_is_recorded_when_the_primary_fails():
    agent = _agent()

    async def call(llm):
        if llm is PRIMARY:
            raise RuntimeError("primary unavailable")
        return "answer"

    assert await agent.with_model_fallback(call) == "answer"
    assert agent.model_used == "groq-test"


async def test_every_route_is_tried_for_every_attempt_before_failing():
    agent = _agent()
    calls: list[object] = []

    async def call(llm):
        calls.append(llm)
        raise RuntimeError("unavailable")

    with pytest.raises(AIExecutionError):
        await agent.with_model_fallback(call)
    assert calls == [PRIMARY, FALLBACK, PRIMARY, FALLBACK]
    assert agent.model_used is None


def test_run_model_lists_distinct_models_that_completed_steps():
    activity = [
        {"status": "started", "model": None},
        {"status": "complete", "model": "gemini-test"},
        {"status": "complete", "model": "groq-test"},
        {"status": "complete", "model": "gemini-test"},
        {"status": "failed", "model": "other"},
    ]

    assert models_used(activity) == "gemini-test, groq-test"
    assert models_used([]) is None
