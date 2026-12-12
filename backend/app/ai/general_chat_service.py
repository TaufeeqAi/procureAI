"""Global procurement assistant: a bounded tool-calling loop over read-only data."""

from __future__ import annotations

import json
import logging
from typing import Any

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.config import get_ai_settings
from app.ai.errors import AIConfigurationError
from app.ai.runtime import build_llm
from app.models.ai_recommendation import AIRecommendation
from app.models.quote import Quote
from app.models.requisition import Requisition
from app.models.supplier import Supplier

logger = logging.getLogger(__name__)

GENERAL_SYSTEM_PROMPT = """
You are the Procurement AI Assistant.
You help procurement professionals with system-wide questions.
RULES:
1. Use the available tools to fetch real data. Never fabricate numbers.
2. Be concise and actionable.
3. If a tool returns no data or an error, say so honestly and explain what went wrong.
4. Format lists with bullets when helpful.
"""

MAX_TOOL_ROUNDS = 3


def extract_text(response: Any) -> str:
    """Extract text from the content shapes Gemini and Groq return."""
    if not response:
        return ""
    content = getattr(response, "content", None)
    if content is None:
        return str(response).strip()
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if "text" in item:
                    parts.append(str(item["text"]))
                elif "content" in item:
                    parts.append(str(item["content"]))
        return "\n".join(parts).strip() if parts else str(content).strip()
    if isinstance(content, dict):
        for key in ("text", "content", "answer", "response"):
            if isinstance(content.get(key), str):
                return content[key].strip()
        return str(content).strip()
    return str(content).strip()


class GeneralChatService:
    """Answers portfolio-level questions with read-only database tools."""

    def __init__(self, db: AsyncSession):
        self.db = db
        self.tools = self._build_tools()

    def _build_tools(self) -> list[StructuredTool]:
        return [
            StructuredTool.from_function(
                coroutine=self._get_dashboard_summary,
                name="get_dashboard_summary",
                description=(
                    "Get current dashboard KPIs: open PRs, AI-ready recommendations, pending approvals, exceptions."
                ),
            ),
            StructuredTool.from_function(
                coroutine=self._get_pending_approvals,
                name="get_pending_approvals",
                description="Get the PRs currently awaiting approval with their material, status, and exception count.",
            ),
            StructuredTool.from_function(
                coroutine=self._get_supplier_risks,
                name="get_supplier_risks",
                description="Get suppliers flagged with elevated risk (quality or delivery issues).",
            ),
            StructuredTool.from_function(
                coroutine=self._get_cost_savings,
                name="get_cost_savings",
                description=(
                    "Get cost-saving opportunities: quotes below a supplier's average price, with estimated savings."
                ),
            ),
        ]

    # --- tools -------------------------------------------------------------

    async def _get_dashboard_summary(self) -> str:
        try:
            requisitions = (await self.db.execute(select(Requisition))).scalars().all()
            recommendations = (await self.db.execute(select(AIRecommendation))).scalars().all()
            return json.dumps(
                {
                    "open_prs": len([pr for pr in requisitions if str(pr.status).upper() != "COMPLETED"]),
                    "ai_ready_recommendations": len([r for r in recommendations if r.recommendation_state == "READY"]),
                    "pending_approvals": len(
                        [pr for pr in requisitions if str(pr.status).upper() in ("ANALYSIS_READY", "AWAITING_APPROVAL")]
                    ),
                    "exceptions": len([pr for pr in requisitions if pr.exceptions]),
                }
            )
        except Exception:
            logger.exception("Error fetching dashboard summary")
            return json.dumps({"error": "Failed to retrieve dashboard data."})

    async def _get_pending_approvals(self) -> str:
        try:
            requisitions = (
                await self.db.execute(
                    select(Requisition).where(Requisition.status.in_(["ANALYSIS_READY", "AWAITING_APPROVAL"]))
                )
            ).scalars().all()
            items = [
                {
                    "pr_number": r.pr_number,
                    "material": r.material_name,
                    "status": str(r.status),
                    "exceptions": len(r.exceptions) if r.exceptions else 0,
                }
                for r in requisitions
            ]
            return json.dumps(items) if items else "No PRs currently awaiting approval."
        except Exception:
            logger.exception("Error fetching pending approvals")
            return json.dumps({"error": "Failed to retrieve pending approvals."})

    async def _get_supplier_risks(self) -> str:
        try:
            suppliers = (await self.db.execute(select(Supplier))).scalars().all()
            risky = [
                {
                    "name": s.name,
                    "risk_level": str(s.risk_level),
                    "quality_acceptance_rate": float(s.quality_acceptance_rate) if s.quality_acceptance_rate else None,
                    "on_time_delivery_rate": float(s.on_time_delivery_rate) if s.on_time_delivery_rate else None,
                }
                for s in suppliers
                if s.risk_level in ("HIGH", "MEDIUM")
                or (s.quality_acceptance_rate and float(s.quality_acceptance_rate) < 0.93)
            ]
            return json.dumps(risky) if risky else "No suppliers currently flagged with elevated risk."
        except Exception:
            logger.exception("Error fetching supplier risks")
            return json.dumps({"error": "Failed to retrieve supplier risk data."})

    async def _get_cost_savings(self) -> str:
        try:
            quotes = (await self.db.execute(select(Quote))).scalars().all()
            suppliers = {s.id: s for s in (await self.db.execute(select(Supplier))).scalars().all()}
            pr_numbers = {
                r.id: r.pr_number for r in (await self.db.execute(select(Requisition))).scalars().all()
            }
            opportunities = []
            total_savings = 0.0
            for q in quotes:
                supplier = suppliers.get(q.supplier_id)
                if not (supplier and supplier.average_unit_price_amount and q.unit_price_amount):
                    continue
                if q.unit_price_amount < supplier.average_unit_price_amount:
                    savings = (supplier.average_unit_price_amount - q.unit_price_amount) * (q.quantity or 1)
                    total_savings += savings
                    opportunities.append(
                        {
                            "pr_number": pr_numbers.get(q.requisition_id, q.requisition_id),
                            "supplier": supplier.name,
                            "quoted_price": q.unit_price_amount,
                            "benchmark": supplier.average_unit_price_amount,
                            "savings": round(savings, 2),
                        }
                    )
            if not opportunities:
                return "No cost-saving opportunities currently identified."
            return json.dumps(
                {"total_estimated_savings_inr": round(total_savings, 2), "opportunities": opportunities}
            )
        except Exception:
            logger.exception("Error fetching cost savings")
            return json.dumps({"error": "Failed to retrieve cost-saving opportunities."})

    # --- loop --------------------------------------------------------------

    async def answer(self, message: str) -> dict[str, str]:
        config = get_ai_settings()
        if not config.gemini_api_key:
            raise AIConfigurationError("GEMINI_API_KEY is not configured.")

        llm = build_llm(config.ai, config.groq_api_key, config.gemini_api_key, config.gemini_model)
        llm_with_tools = llm.bind_tools(self.tools)
        messages: list[BaseMessage] = [SystemMessage(content=GENERAL_SYSTEM_PROMPT), HumanMessage(content=message)]

        response = None
        for round_number in range(MAX_TOOL_ROUNDS):
            try:
                response = await llm_with_tools.ainvoke(messages)
            except Exception:
                logger.exception("Assistant model call failed on round %s", round_number)
                return {
                    "answer": "I encountered an error while processing your request. Please try again later.",
                    "mode": "general",
                }
            if not getattr(response, "tool_calls", None):
                break

            messages.append(response)
            for tool_call in response.tool_calls:
                tool = next((t for t in self.tools if t.name == tool_call["name"]), None)
                if tool is None:
                    content = f"Tool '{tool_call['name']}' not found."
                else:
                    try:
                        content = str(await tool.ainvoke(tool_call["args"]))
                    except Exception as exc:
                        logger.exception("Assistant tool %s failed", tool_call["name"])
                        content = f"Error executing tool '{tool_call['name']}': {exc}"
                messages.append(ToolMessage(content=content, tool_call_id=tool_call["id"]))

        answer = ""
        if response is not None:
            if getattr(response, "tool_calls", None):
                # Still asking for tools after the last round: force a text summary.
                messages.append(
                    SystemMessage(
                        content=(
                            "You have reached the maximum number of tool calls. Provide a final text summary "
                            "based on the information gathered so far. Do not make any more tool calls."
                        )
                    )
                )
                try:
                    answer = extract_text(await llm_with_tools.ainvoke(messages))
                except Exception:
                    logger.exception("Assistant final summary call failed")
                    answer = "I gathered some information but encountered an error generating the final summary."
            else:
                answer = extract_text(response)

        if not answer.strip():
            answer = (
                "I processed your request but couldn't generate a text response. "
                "Please try rephrasing your question."
            )
        return {"answer": answer.strip(), "mode": "general"}
