from __future__ import annotations

from datetime import date

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.calculations.benchmarking import price_variance_percent
from app.calculations.pricing import compute_landed_cost


class LandedCostInput(BaseModel):
    unit_price_inr: float = Field(ge=0)
    quantity: int = Field(gt=0)
    freight_inr: float = Field(ge=0)
    tax_rate_percent: float = Field(ge=0, le=100)


class BenchmarkInput(BaseModel):
    current_price_inr: float = Field(ge=0)
    benchmark_inr: float = Field(ge=0)


class DeliveryInput(BaseModel):
    required_date: date
    quoted_delivery_date: date


def _landed_cost(unit_price_inr: float, quantity: int, freight_inr: float, tax_rate_percent: float) -> dict:
    result = compute_landed_cost(
        quantity=quantity,
        unit_price=unit_price_inr,
        freight=freight_inr,
        tax_rate_percent=tax_rate_percent,
        currency="INR",
    )
    return result.model_dump(mode="json")


def _benchmark(current_price_inr: float, benchmark_inr: float) -> dict:
    return {
        "current_price_inr": current_price_inr,
        "benchmark_inr": benchmark_inr,
        "variance_percent": price_variance_percent(current_price_inr, benchmark_inr),
    }


def _delivery(required_date: date, quoted_delivery_date: date) -> dict:
    slack = (required_date - quoted_delivery_date).days
    return {"delivery_slack_days": slack, "on_or_before_required_date": slack >= 0}

procurement_tools = [
    StructuredTool.from_function(
        _landed_cost,
        name="calculate_landed_cost",
        description="Calculate landed cost using the deterministic financial engine. Never calculate taxes manually.",
        args_schema=LandedCostInput,
    ),
    StructuredTool.from_function(
        _benchmark,
        name="calculate_price_variance",
        description="Calculate current quote variance against the authoritative benchmark.",
        args_schema=BenchmarkInput,
    ),
    StructuredTool.from_function(
        _delivery,
        name="calculate_delivery_slack",
        description="Calculate delivery schedule slack against the required date.",
        args_schema=DeliveryInput,
    ),
]

