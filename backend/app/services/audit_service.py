"""The audit log: who did what to which record, and when.

Events are added to the caller's transaction, so an event is saved exactly
when the change it describes is.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.logging import request_id_var
from app.models.organization import AuditEvent


async def record_audit(
    db: AsyncSession,
    *,
    organization_id: str,
    actor_user_id: str | None,
    action: str,
    entity_type: str,
    entity_id: str | None,
    details: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details or {},
        request_id=request_id_var.get() or None,
    )
    db.add(event)
    return event


async def list_events(db: AsyncSession, *, limit: int = 100) -> list[AuditEvent]:
    """The current company's most recent events (the session's company
    filter applies)."""
    return list(
        (
            await db.execute(
                select(AuditEvent)
                .options(selectinload(AuditEvent.actor))
                .order_by(desc(AuditEvent.created_at))
                .limit(limit)
            )
        ).scalars()
    )
