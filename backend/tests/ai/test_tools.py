"""The read-only deterministic tools import and delegate to the truth engine."""

from app.ai.tools import procurement_tools


def _tool(name: str):
    return next(tool for tool in procurement_tools if tool.name == name)


def test_landed_cost_tool_uses_the_pricing_engine():
    result = _tool("calculate_landed_cost").invoke(
        {"unit_price_inr": 1180, "quantity": 200, "freight_inr": 3000, "tax_rate_percent": 18}
    )

    # Same hero-scenario numbers as tests/calculations/test_pricing.py.
    assert result["total"] == {"currency": "INR", "amount": 282020.0}


def test_price_variance_tool():
    result = _tool("calculate_price_variance").invoke({"current_price_inr": 110, "benchmark_inr": 100})

    assert result["variance_percent"] == 10.0


def test_delivery_slack_tool():
    result = _tool("calculate_delivery_slack").invoke(
        {"required_date": "2026-09-25", "quoted_delivery_date": "2026-09-28"}
    )

    assert result == {"delivery_slack_days": -3, "on_or_before_required_date": False}
