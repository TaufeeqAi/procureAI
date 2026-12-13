from __future__ import annotations

import json
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.ai.errors import (
    AIConfigurationError,
    AIExecutionError,
    AIOutputValidationError,
)
from app.ai.schemas import AIQuestionRequest, AIQuestionResponse, ProcurementAIRunOut
from app.ai.service import ProcurementAIService
from app.api.deps import DbSession, OrgContext, require
from app.core.exceptions import AppError
from app.core.permissions import Permission
from app.core.rate_limit import limit_ai_requests
from app.models.requisition import Requisition
from app.services import ai_run_service

router = APIRouter(
    prefix="/ai",
    tags=["ai"],
)

# Every route that calls a language model; /ai/activity only reads the
# database. The permission check comes first so the AI allowance is
# counted per signed-in person (see app/core/rate_limit.py).
RunsAI = Annotated[OrgContext, require(Permission.RUN_AI)]
RATE_LIMITED = [require(Permission.RUN_AI), Depends(limit_ai_requests)]


class StreamQuery(BaseModel):
    thread_id: str | None = None


def _sse(
    event_name: str,
    payload: dict,
) -> str:
    body = json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
    )

    return (
        f"event: {event_name}\n"
        f"data: {body}\n\n"
    )


@router.post(
    "/procurement/{pr_number}",
    response_model=ProcurementAIRunOut,
    response_model_by_alias=True,
    dependencies=RATE_LIMITED,
)
async def run_procurement_ai(
    pr_number: str,
    db: DbSession,
    ctx: RunsAI,
):
    try:
        return await ProcurementAIService().run(
            db,
            pr_number,
            triggered_by_id=ctx.user.id,
        )
    except (
        AIConfigurationError,
        AIExecutionError,
        AIOutputValidationError,
    ) as exc:
        raise AppError(
            str(exc),
            code=getattr(
                exc,
                "code",
                "ai_request_failed",
            ),
        ) from exc


@router.post(
    "/procurement/{pr_number}/stream",
    dependencies=RATE_LIMITED,
)
async def stream_procurement_ai(
    pr_number: str,
    db: DbSession,
    ctx: RunsAI,
    body: StreamQuery | None = None,
):
    service = ProcurementAIService()

    try:
        service.ensure_configured()
    except AIConfigurationError as exc:
        raise AppError(
            str(exc),
            code="ai_not_configured",
        ) from exc

    requisition_check = await db.execute(
        select(Requisition).where(Requisition.pr_number == pr_number)
    )
    if requisition_check.scalar_one_or_none() is None:
        raise AppError(
            f"No requisition '{pr_number}'.",
            code="not_found",
        )

    async def generator():
        try:
            async for payload in service.stream(
                db,
                pr_number,
                thread_id=(
                    body.thread_id
                    if body
                    else None
                ),
                triggered_by_id=ctx.user.id,
            ):
                yield _sse(
                    payload["type"],
                    payload,
                )
        except Exception as exc:
            error_payload = {
                "type": "run.failed",
                "pr_number": pr_number,
                "data": {
                    "code": getattr(
                        exc,
                        "code",
                        "ai_stream_failed",
                    ),
                    "message": str(exc),
                },
            }

            yield _sse(
                "run.failed",
                error_payload,
            )

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": (
                "no-cache, no-transform"
            ),
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post(
    "/procurement/{pr_number}/ask",
    response_model=AIQuestionResponse,
    response_model_by_alias=True,
    dependencies=RATE_LIMITED,
)
async def ask_procurement_ai(
    pr_number: str,
    body: AIQuestionRequest,
    db: DbSession,
):
    service = ProcurementAIService()
    try:
        return await service.ask(
            db,
            pr_number,
            body.question,
            thread_id=body.thread_id,
        )
    except (
        AIConfigurationError,
        AIExecutionError,
        AIOutputValidationError,
    ) as exc:
        raise AppError(
            str(exc),
            code=getattr(
                exc,
                "code",
                "ai_request_failed",
            ),
        ) from exc


@router.get("/activity")
async def get_ai_activity(
    db: DbSession,
    limit: int = Query(default=50, ge=1, le=500),
    days: int = Query(default=30, ge=1, le=365),
):
    """Agent steps recorded by live AI runs across all requisitions, newest first."""
    activities = await ai_run_service.list_recent_activity(db, limit=limit, days=days)
    return {"activities": activities, "total": len(activities)}
