from __future__ import annotations

import re
from contextlib import asynccontextmanager
from dataclasses import dataclass

from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq

from app.ai.config import AISettings, Settings
from app.ai.errors import AIConfigurationError


def _checkpoint_dsn(sync_database_url: str) -> str:
    return re.sub(r"^postgresql\+psycopg://", "postgresql://", sync_database_url)


@dataclass(frozen=True)
class ModelRoute:
    """One model in the ordered routing chain, with the name reported in
    run records so an audit shows which model actually produced an output."""

    name: str
    llm: BaseChatModel


def build_model_chain(
    settings: AISettings,
    groq_api_key: str | None,
    gemini_api_key: str | None,
    gemini_model: str,
) -> list[ModelRoute]:
    """Ordered model routes: Gemini first, then Groq when configured."""
    if not gemini_api_key:
        raise AIConfigurationError("GEMINI_API_KEY is not configured.")

    routes = [
        ModelRoute(
            name=gemini_model,
            llm=ChatGoogleGenerativeAI(
                model=gemini_model,
                google_api_key=gemini_api_key,
                temperature=settings.temperature,
                max_tokens=settings.max_tokens,
                timeout=settings.timeout_seconds,
                max_retries=settings.max_retries,
            ),
        )
    ]
    if groq_api_key:
        routes.append(
            ModelRoute(
                name=settings.model,
                llm=ChatGroq(
                    model=settings.model,
                    temperature=settings.temperature,
                    max_tokens=settings.max_tokens,
                    timeout=settings.timeout_seconds,
                    max_retries=settings.max_retries,
                    api_key=groq_api_key,
                ),
            )
        )
    return routes


def build_llm(
    settings: AISettings,
    groq_api_key: str | None,
    gemini_api_key: str | None,
    gemini_model: str,
) -> BaseChatModel:
    """A single runnable with Groq attached as an automatic fallback.

    Used where the caller does not need to know which model answered (the
    global assistant). Agents use `build_model_chain` instead so each run
    records the model that produced its output.
    """
    primary, *fallbacks = build_model_chain(settings, groq_api_key, gemini_api_key, gemini_model)
    if fallbacks:
        return primary.llm.with_fallbacks([route.llm for route in fallbacks])
    return primary.llm


@asynccontextmanager
async def checkpoint_context(config: Settings):
    if not config.langgraph_checkpoint_enabled:
        yield None
        return
    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    except ImportError as exc:
        raise AIConfigurationError("langgraph-checkpoint-postgres is not installed.") from exc

    async with AsyncPostgresSaver.from_conn_string(_checkpoint_dsn(config.sync_database_url)) as saver:
        yield saver