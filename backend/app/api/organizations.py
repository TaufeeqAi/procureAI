"""Companies, members and invitations.

`/organizations` and `/invitations/...` work before the caller has a company
(creating one, joining one). `/organization/...` acts on the current company
(see `CurrentOrg` in app/api/deps.py).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.api.deps import CurrentOrg, CurrentUser, DbSession, OrgContext, require, require_signed_in_person
from app.core.auth import Identity
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.core.permissions import Permission
from app.models.organization import MemberRole
from app.schemas.organization import (
    AuditEventOut,
    Invitation,
    InvitationCreate,
    InvitationCreated,
    InvitationPreview,
    Member,
    MemberUpdate,
    OrganizationCreate,
    OrganizationDetail,
    OrganizationSummary,
    OrganizationUpdate,
    role_name,
)
from app.services import audit_service, organization_service, serializers

router = APIRouter(tags=["organizations"])

ManageMembers = Annotated[OrgContext, require(Permission.MANAGE_MEMBERS)]
ManageCompany = Annotated[OrgContext, require(Permission.MANAGE_COMPANY)]


# --- creating and joining ---------------------------------------------------


@router.post(
    "/organizations",
    response_model=OrganizationSummary,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_signed_in_person)],
)
async def create_organization(body: OrganizationCreate, db: DbSession, user: CurrentUser) -> OrganizationSummary:
    """Create a new, empty company with the caller as its owner."""
    membership = await organization_service.create_organization(
        db, user=user, name=body.name, gstin=body.gstin, state_code=body.state_code
    )
    return OrganizationSummary(
        id=membership.organization_id,
        name=membership.organization.name,
        is_demo=False,
        role=role_name(membership.role),
        approval_limit=None,
    )


@router.get("/invitations/{token}", response_model=InvitationPreview, response_model_by_alias=True)
async def preview_invitation(token: str, db: DbSession) -> InvitationPreview:
    """What an invitation link offers. Needs no sign-in: the link itself is
    the secret."""
    invitation = await organization_service.find_invitation(db, token)
    return InvitationPreview(
        organization_name=invitation.organization.name,
        email=invitation.email,
        role=role_name(invitation.role),
        invited_by_name=invitation.invited_by.name if invitation.invited_by else None,
        expires_at=invitation.expires_at,
        status=organization_service.invitation_status(invitation),
    )


@router.post("/invitations/{token}/accept", response_model=OrganizationSummary, response_model_by_alias=True)
async def accept_invitation(
    token: str,
    db: DbSession,
    user: CurrentUser,
    identity: Annotated[Identity, Depends(require_signed_in_person)],
) -> OrganizationSummary:
    """Join the company. The signed-in email must be the invited one."""
    membership = await organization_service.accept_invitation(
        db,
        user=user,
        identity=identity,
        token=token,
        require_verified_email=get_settings().auth_require_verified_email,
    )
    return OrganizationSummary(
        id=membership.organization_id,
        name=membership.organization.name,
        is_demo=membership.organization.is_demo,
        role=role_name(membership.role),
        approval_limit=serializers.approval_limit(membership),
    )


# --- the current company ----------------------------------------------------


@router.get("/organization", response_model=OrganizationDetail, response_model_by_alias=True)
async def get_organization(ctx: CurrentOrg) -> OrganizationDetail:
    """The current company, and the caller's role and permissions in it."""
    return serializers.organization_detail(ctx.membership)


@router.patch("/organization", response_model=OrganizationDetail, response_model_by_alias=True)
async def update_organization(body: OrganizationUpdate, db: DbSession, ctx: ManageCompany) -> OrganizationDetail:
    if ctx.organization.is_demo:
        raise ForbiddenError("The Demo Company can't be changed.", code="demo_not_allowed")
    changes = body.model_dump(include=body.model_fields_set)
    if changes.get("name") is None:
        changes.pop("name", None)
    if changes:
        await organization_service.update_organization(
            db, organization=ctx.organization, actor_user_id=ctx.user.id, changes=changes
        )
    return serializers.organization_detail(ctx.membership)


@router.get("/organization/members", response_model=list[Member], response_model_by_alias=True)
async def list_members(db: DbSession, ctx: CurrentOrg) -> list[Member]:
    members = await organization_service.list_members(db, ctx.organization_id)
    return [serializers.member(m, current_user_id=ctx.user.id) for m in members]


@router.patch("/organization/members/{membership_id}", response_model=Member, response_model_by_alias=True)
async def update_member(membership_id: str, body: MemberUpdate, db: DbSession, ctx: ManageMembers) -> Member:
    """Change a member's role or approval limit (`approvalLimit: null`
    removes the limit)."""
    limit = body.approval_limit
    membership = await organization_service.update_member(
        db,
        organization_id=ctx.organization_id,
        actor=ctx.membership,
        membership_id=membership_id,
        role=MemberRole(body.role) if body.role else None,
        approval_limit_amount=limit.amount if limit else None,
        approval_limit_currency=limit.currency if limit else "INR",
        set_limit="approval_limit" in body.model_fields_set,
    )
    return serializers.member(membership, current_user_id=ctx.user.id)


@router.delete("/organization/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(membership_id: str, db: DbSession, ctx: ManageMembers) -> Response:
    await organization_service.remove_member(
        db, organization_id=ctx.organization_id, actor=ctx.membership, membership_id=membership_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/organization/invitations", response_model=list[Invitation], response_model_by_alias=True)
async def list_invitations(db: DbSession, ctx: ManageMembers) -> list[Invitation]:
    """Invitations not yet accepted, withdrawn or expired."""
    rows = await organization_service.list_pending_invitations(db, ctx.organization_id)
    return [serializers.invitation(row) for row in rows]


@router.post(
    "/organization/invitations",
    response_model=InvitationCreated,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
)
async def create_invitation(body: InvitationCreate, db: DbSession, ctx: ManageMembers) -> InvitationCreated:
    """Invite someone by email. Returns the link's token once; share the
    link yourself (email delivery comes later)."""
    limit = body.approval_limit
    invitation, token = await organization_service.create_invitation(
        db,
        organization_id=ctx.organization_id,
        actor=ctx.membership,
        email=body.email,
        role=MemberRole(body.role),
        approval_limit_amount=limit.amount if limit else None,
        approval_limit_currency=limit.currency if limit else "INR",
    )
    return InvitationCreated(invitation=serializers.invitation(invitation), token=token)


@router.delete("/organization/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(invitation_id: str, db: DbSession, ctx: ManageMembers) -> Response:
    await organization_service.revoke_invitation(
        db, organization_id=ctx.organization_id, actor=ctx.membership, invitation_id=invitation_id
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/organization/audit-events", response_model=list[AuditEventOut], response_model_by_alias=True)
async def list_audit_events(
    db: DbSession, _: ManageMembers, limit: Annotated[int, Query(ge=1, le=500)] = 100
) -> list[AuditEventOut]:
    """The current company's audit log, newest first."""
    return [serializers.audit_event(event) for event in await audit_service.list_events(db, limit=limit)]
