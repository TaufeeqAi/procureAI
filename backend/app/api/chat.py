from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.ai.errors import AIConfigurationError
from app.ai.general_chat_service import GeneralChatService
from app.api.deps import DbSession, require
from app.core.exceptions import AppError
from app.core.permissions import Permission
from app.core.rate_limit import limit_ai_requests

router = APIRouter(prefix="/ai", tags=["ai-chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    thread_id: str | None = None


class ChatResponse(BaseModel):
    answer: str
    mode: str = "general"


@router.post(
    "/chat",
    response_model=ChatResponse,
    dependencies=[require(Permission.RUN_AI), Depends(limit_ai_requests)],
)
async def chat(request: ChatRequest, db: DbSession) -> ChatResponse:
    """Global assistant for portfolio-level questions (pending approvals,
    supplier risk, savings, dashboard KPIs). Per-requisition questions go to
    POST /ai/procurement/{pr_number}/ask instead."""
    try:
        result = await GeneralChatService(db).answer(request.message)
    except AIConfigurationError as exc:
        raise AppError(str(exc), code="ai_not_configured") from exc
    return ChatResponse(**result)
