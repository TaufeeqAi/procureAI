"""Turning company, member and invitation rows into API schemas."""

from __future__ import annotations

from app.core.permissions import permissions_for
from app.models.organization import AuditEvent, OrganizationInvitation, OrganizationMembership
from app.schemas.common import Money
from app.schemas.organization import AuditEventOut, Invitation, Member, OrganizationDetail, role_name
from app.services.organization_service import invitation_status


def approval_limit(row: OrganizationMembership | OrganizationInvitation) -> Money | None:
    if row.approval_limit_amount is None:
        return None
    return Money(currency=row.approval_limit_currency or "INR", amount=row.approval_limit_amount)


def organization_detail(membership: OrganizationMembership) -> OrganizationDetail:
    organization = membership.organization
    kind = organization.kind
    return OrganizationDetail(
        id=organization.id,
        name=organization.name,
        kind=kind.value if hasattr(kind, "value") else str(kind),
        gstin=organization.gstin,
        state_code=organization.state_code,
        is_demo=organization.is_demo,
        created_at=organization.created_at,
        role=role_name(membership.role),
        permissions=permissions_for(membership.role),
        approval_limit=approval_limit(membership),
    )


def member(membership: OrganizationMembership, *, current_user_id: str) -> Member:
    return Member(
        id=membership.id,
        user_id=membership.user_id,
        name=membership.user.name,
        email=membership.user.email,
        role=role_name(membership.role),
        approval_limit=approval_limit(membership),
        joined_at=membership.created_at,
        is_you=membership.user_id == current_user_id,
    )


def invitation(row: OrganizationInvitation) -> Invitation:
    return Invitation(
        id=row.id,
        email=row.email,
        role=role_name(row.role),
        approval_limit=approval_limit(row),
        invited_by_name=row.invited_by.name if row.invited_by else None,
        created_at=row.created_at,
        expires_at=row.expires_at,
        status=invitation_status(row),
    )


def audit_event(event: AuditEvent) -> AuditEventOut:
    return AuditEventOut(
        id=event.id,
        action=event.action,
        entity_type=event.entity_type,
        entity_id=event.entity_id,
        actor_name=event.actor.name if event.actor else None,
        details=event.details or {},
        created_at=event.created_at,
    )
