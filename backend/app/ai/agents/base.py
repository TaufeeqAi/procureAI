from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import TypeVar

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel

from app.ai.config import AISettings
from app.ai.errors import AIExecutionError, AIOutputValidationError
from app.ai.runtime import ModelRoute, build_model_chain

T = TypeVar("T", bound=BaseModel)
R = TypeVar("R")


class BaseProcurementAgent:
    name = "base_agent"
    label = "Base Agent"

    def __init__(self, ai_settings: AISettings, groq_api_key: str, gemini_api_key: str, gemini_model: str):
        self.ai_settings = ai_settings
        self.routes: list[ModelRoute] = build_model_chain(ai_settings, groq_api_key, gemini_api_key, gemini_model)
        # The model that produced this agent's last successful output. Each
        # graph run builds fresh agent instances, so this is per-run state.
        self.model_used: str | None = None

    async def with_model_fallback(self, call: Callable[[BaseChatModel], Awaitable[R]]) -> R:
        """Run `call` against each model route in order until one succeeds.

        Each attempt walks the whole chain (primary, then fallback) under its
        own timeout, so the recorded `model_used` is always the model that
        actually returned the output.
        """
        last_error: Exception | None = None
        for _attempt in range(self.ai_settings.max_agent_attempts):
            for route in self.routes:
                try:
                    async with asyncio.timeout(self.ai_settings.timeout_seconds):
                        result = await call(route.llm)
                except Exception as exc:  # bounded by attempts x routes
                    last_error = exc
                    continue
                self.model_used = route.name
                return result

        raise AIExecutionError(
            f"{self.name} failed after {self.ai_settings.max_agent_attempts} attempts "
            f"across {len(self.routes)} model(s): {last_error}"
        ) from last_error

    async def structured(self, prompt: str, schema: type[T]) -> T:
        async def call(llm: BaseChatModel) -> T:
            # Plain structured output (no include_raw) avoids strict
            # tool_choice="required" failures on models that reply in text.
            parsed = await llm.with_structured_output(schema).ainvoke(prompt)
            if parsed is None:
                raise AIOutputValidationError("LLM returned no structured output.")
            if isinstance(parsed, schema):
                return parsed
            return schema.model_validate(parsed)

        return await self.with_model_fallback(call)
