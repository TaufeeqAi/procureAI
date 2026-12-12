from app.ai.config import AISettings
from app.ai.graphs.procurement import build_procurement_graph


def test_graph_builds_with_current_langgraph_package(monkeypatch):
    # Model clients are constructed without any network call, so fake API
    # keys are sufficient to build the graph.
    settings = AISettings(
        model="qwen/qwen3-32b",
        temperature=0,
        max_tokens=512,
        timeout_seconds=30,
        max_retries=0,
        max_agent_attempts=1,
        graph_version="test",
        prompt_version="test",
    )
    graph = build_procurement_graph(
        ai_settings=settings,
        groq_api_key="test-key",
        gemini_api_key="test-key",
        gemini_model="gemini-test",
        checkpointer=None,
    )
    nodes = set(graph.get_graph().nodes)
    assert {"requirement", "supplier", "quote", "risk", "negotiation", "analyst"}.issubset(nodes)

