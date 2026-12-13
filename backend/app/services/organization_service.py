"""Companies, their members and invitations.

The tables here (memberships, invitations, users, organizations) carry no
row-level security and aren't filtered automatically, because sign-in and
joining a company happen before a request has a company. Every query in
this module therefore names its company explicitly.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.auth import Identity
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError
from app.models.organization import (
    DEMO_ORGANIZATION_ID,
    DEMO_USER_ID,
    MemberRole,
    Organization,
    OrganizationInvitation,
    OrganizationKind,
    OrganizationMembership,
    UserStatus,
)
from app.models.user import ActorRole, User
from app.services.audit_service import record_audit

INVITATION_LIFETIME = timedelta(days=7)
LAST_OWNER_MESSAGE = "A company needs at least one owner. Make someone else an owner first."


def _now() -> datetime:
    return datetime.now(UTC)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _normalize_email(email: str) -> str:
    return email.strip().lower()


# --- people -------------------------------------------------------------------


async def get_or_create_user(db: AsyncSession, identity: Identity) -> User:
    """Our user for a signed-in person, created on first sign-in. The
    provider's name and email are copied over each time they change."""
    user = (await db.execute(select(User).where(User.auth_subject == identity.subject))).scalar_one_or_none()
    if user is None:
        name = identity.name or (identity.email.split("@")[0] if identity.email else "New user")
        user = User(
            name=name[:200],
            email=identity.email,
            auth_subject=identity.subject,
            role=ActorRole.BUYER,
            status=UserStatus.ACTIVE,
        )
        db.add(user)
        try:
            await db.commit()
        except IntegrityError:
            # The same person's first two requests raced; the other one won.
            await db.rollback()
            user = (await db.execute(select(User).where(User.auth_subject == identity.subject))).scalar_one()
        return user

    changed = False
    if identity.email and identity.email != user.email:
        user.email = identity.email
        changed = True
    if identity.name and identity.name != user.name:
        user.name = identity.name[:200]
        changed = True
    if changed:
        await db.commit()
    return user


async def ensure_demo_identity(db: AsyncSession) -> None:
    """Create the Demo Company, the shared demo user and the membership
    joining them, if missing. The migration creates them; this restores
    them after a test or a reset empties the tables."""
    if await db.get(Organization, DEMO_ORGANIZATION_ID) is None:
        db.add(Organization(id=DEMO_ORGANIZATION_ID, name="Demo Company", kind=OrganizationKind.BUYER, is_demo=True))
    if await db.get(User, DEMO_USER_ID) is None:
        db.add(User(id=DEMO_USER_ID, name="Demo User", role=ActorRole.BUYER, status=UserStatus.ACTIVE))
    await db.flush()
    membership = await find_membership(db, DEMO_USER_ID, DEMO_ORGANIZATION_ID)
    if membership is None:
        db.add(
            OrganizationMembership(
                organization_id=DEMO_ORGANIZATION_ID,
                user_id=DEMO_USER_ID,
                role=MemberRole.APPROVER,
                approval_limit_amount=None,
            )
        )
    await db.commit()


# --- memberships --------------------------------------------------------------


async def find_membership(
    db: AsyncSession, user_id: str, organization_id: str | None = None
) -> OrganizationMembership | None:
    """The user's membership in `organization_id`, or their first company's
    when no company is named."""
    query = (
        select(OrganizationMembership)
        .options(selectinload(OrganizationMembership.organization))
        .where(OrganizationMembership.user_id == user_id)
    )
    if organization_id is not None:
        query = query.where(OrganizationMembership.organization_id == organization_id)
    query = query.order_by(OrganizationMembership.created_at, OrganizationMembership.id).limit(1)
    return (await db.execute(query)).scalar_one_or_none()


async def list_user_memberships(db: AsyncSession, user_id: str) -> list[OrganizationMembership]:
    return list(
        (
            await db.execute(
                select(OrganizationMembership)
                .options(selectinload(OrganizationMembership.organization))
                .where(OrganizationMembership.user_id == user_id)
                .order_by(OrganizationMembership.created_at, OrganizationMembership.id)
            )
        ).scalars()
    )


async def list_members(db: AsyncSession, organization_id: str) -> list[OrganizationMembership]:
    return list(
        (
            await db.execute(
                select(OrganizationMembership)
                .options(selectinload(OrganizationMembership.user))
                .where(OrganizationMembership.organization_id == organization_id)
                .order_by(OrganizationMembership.created_at, OrganizationMembership.id)
            )
        ).scalars()
    )


async def _owner_count(db: AsyncSession, organization_id: str) -> int:
    return (
        await db.execute(
            select(func.count())
            .select_from(OrganizationMembership)
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.role == MemberRole.OWNER,
            )
        )
    ).scalar_one()


async def _member_in(db: AsyncSession, organization_id: str, membership_id: str) -> OrganizationMembership:
    membership = (
        await db.execute(
            select(OrganizationMembership)
            .options(selectinload(OrganizationMembership.user))
            .where(
                OrganizationMembership.id == membership_id,
                OrganizationMembership.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if membership is None:
        raise NotFoundError("No such member in this company.", code="member_not_found")
    return membership


def _check_owner_rules(actor_role: MemberRole, target_role: MemberRole, new_role: MemberRole | None) -> None:
    if actor_role != MemberRole.OWNER and (target_role == MemberRole.OWNER or new_role == MemberRole.OWNER):
        raise ForbiddenError("Only an owner can add, change or remove an owner.", code="owner_required")


async def update_member(
    db: AsyncSession,
    *,
    organization_id: str,
    actor: OrganizationMembership,
    membership_id: str,
    role: MemberRole | None,
    approval_limit_amount: float | None,
    approval_limit_currency: str,
    set_limit: bool,
) -> OrganizationMembership:
    membership = await _member_in(db, organization_id, membership_id)
    _check_owner_rules(MemberRole(actor.role), MemberRole(membership.role), role)

    before = {"role": str(membership.role), "approval_limit_amount": membership.approval_limit_amount}
    if role is not None and role != membership.role:
        if membership.role == MemberRole.OWNER and await _owner_count(db, organization_id) <= 1:
            raise ConflictError(LAST_OWNER_MESSAGE, code="last_owner")
        membership.role = role
    if set_limit:
        membership.approval_limit_amount = approval_limit_amount
        membership.approval_limit_currency = approval_limit_currency

    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor.user_id,
        action="member.updated",
        entity_type="membership",
        entity_id=membership.id,
        details={
            "user_id": membership.user_id,
            "before": before,
            "after": {"role": str(membership.role), "approval_limit_amount": membership.approval_limit_amount},
        },
    )
    await db.commit()
    return membership


async def remove_member(
    db: AsyncSession, *, organization_id: str, actor: OrganizationMembership, membership_id: str
) -> None:
    membership = await _member_in(db, organization_id, membership_id)
    _check_owner_rules(MemberRole(actor.role), MemberRole(membership.role), None)
    if membership.role == MemberRole.OWNER and await _owner_count(db, organization_id) <= 1:
        raise ConflictError(LAST_OWNER_MESSAGE, code="last_owner")

    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor.user_id,
        action="member.removed",
        entity_type="membership",
        entity_id=membership.id,
        details={"user_id": membership.user_id, "role": str(membership.role)},
    )
    await db.delete(membership)
    await db.commit()


# --- companies ----------------------------------------------------------------


async def create_organization(
    db: AsyncSession, *, user: User, name: str, gstin: str | None, state_code: str | None
) -> OrganizationMembership:
    """A new, empty company with `user` as its owner."""
    organization = Organization(
        name=name.strip(), kind=OrganizationKind.BUYER, gstin=gstin, state_code=state_code, is_demo=False
    )
    db.add(organization)
    await db.flush()
    membership = OrganizationMembership(organization_id=organization.id, user_id=user.id, role=MemberRole.OWNER)
    db.add(membership)
    await db.flush()
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=user.id,
        action="organization.created",
        entity_type="organization",
        entity_id=organization.id,
        details={"name": organization.name},
    )
    await db.commit()
    await db.refresh(membership, ["organization"])
    return membership


async def update_organization(
    db: AsyncSession,
    *,
    organization: Organization,
    actor_user_id: str,
    changes: dict[str, str | None],
) -> Organization:
    before = {key: getattr(organization, key) for key in changes}
    for key, value in changes.items():
        setattr(organization, key, value)
    await record_audit(
        db,
        organization_id=organization.id,
        actor_user_id=actor_user_id,
        action="organization.updated",
        entity_type="organization",
        entity_id=organization.id,
        details={"before": before, "after": changes},
    )
    await db.commit()
    return organization


# --- invitations --------------------------------------------------------------


def invitation_status(invitation: OrganizationInvitation, now: datetime | None = None) -> str:
    now = now or _now()
    if invitation.revoked_at is not None:
        return "REVOKED"
    if invitation.accepted_at is not None:
        return "ACCEPTED"
    if invitation.expires_at <= now:
        return "EXPIRED"
    return "PENDING"


async def list_pending_invitations(db: AsyncSession, organization_id: str) -> list[OrganizationInvitation]:
    return list(
        (
            await db.execute(
                select(OrganizationInvitation)
                .options(selectinload(OrganizationInvitation.invited_by))
                .where(
                    OrganizationInvitation.organization_id == organization_id,
                    OrganizationInvitation.accepted_at.is_(None),
                    OrganizationInvitation.revoked_at.is_(None),
                    OrganizationInvitation.expires_at > _now(),
                )
                .order_by(OrganizationInvitation.created_at.desc())
            )
        ).scalars()
    )


async def create_invitation(
    db: AsyncSession,
    *,
    organization_id: str,
    actor: OrganizationMembership,
    email: str,
    role: MemberRole,
    approval_limit_amount: float | None,
    approval_limit_currency: str,
) -> tuple[OrganizationInvitation, str]:
    """An invitation and its one-time token. Only the token's hash is kept,
    so the link can't be shown again; inviting the same address again
    replaces the earlier link."""
    _check_owner_rules(MemberRole(actor.role), MemberRole.VIEWER, role)
    email = _normalize_email(email)

    already_member = (
        await db.execute(
            select(OrganizationMembership.id)
            .join(User, User.id == OrganizationMembership.user_id)
            .where(OrganizationMembership.organization_id == organization_id, func.lower(User.email) == email)
        )
    ).first()
    if already_member is not None:
        raise ConflictError(f"{email} is already a member of this company.", code="already_member")

    now = _now()
    for previous in await list_pending_invitations(db, organization_id):
        if previous.email == email:
            previous.revoked_at = now

    token = secrets.token_urlsafe(32)
    invitation = OrganizationInvitation(
        organization_id=organization_id,
        email=email,
        role=role,
        approval_limit_amount=approval_limit_amount,
        approval_limit_currency=approval_limit_currency,
        token_hash=hash_token(token),
        invited_by_id=actor.user_id,
        created_at=now,
        expires_at=now + INVITATION_LIFETIME,
    )
    db.add(invitation)
    await db.flush()
    await record_audit(
        db,
        organization_id=organization_id,
        actor_user_id=actor.user_id,
        action="invitation.created",
        entity_type="invitation",
        entity_id=invitation.id,
        details={"email": email, "role": str(role), "approval_limit_amount": approval_limit_amount},
    )
    await db.commit()
    await db.refresh(invitation, ["invited_by"])
    return invitation, token


async def revoke_invitation(
    db: AsyncSession, *, organization_id: str, actor: OrganizationMembership, invitation_id: str
) -> None:
    invitation = (
        await db.execute(
            select(OrganizationInvitation).where(
                OrganizationInvitation.id == invitation_id,
                OrganizationInvitation.organization_id == organization_id,
            )
        )
    ).scalar_one_or_none()
    if invitation is None:
        raise NotFoundError("No such invitation in this company.", code="invitation_not_found")
    _check_owner_rules(MemberRole(actor.role), MemberRole.VIEWER, MemberRole(invitation.role))
    if invitation_status(invitation) == "PENDING":
        invitation.revoked_at = _now()
        await record_audit(
            db,
            organization_id=organization_id,
            actor_user_id=actor.user_id,
            action="invitation.revoked",
            entity_type="invitation",
            entity_id=invitation.id,
            details={"email": invitation.email},
        )
        await db.commit()


async def find_invitation(db: AsyncSession, token: str) -> OrganizationInvitation:
    invitation = (
        await db.execute(
            select(OrganizationInvitation)
            .options(
                selectinload(OrganizationInvitation.organization), selectinload(OrganizationInvitation.invited_by)
            )
            .where(OrganizationInvitation.token_hash == hash_token(token))
        )
    ).scalar_one_or_none()
    if invitation is None:
        raise NotFoundError("This invitation link is not valid.", code="invitation_not_found")
    return invitation


async def accept_invitation(
    db: AsyncSession, *, user: User, identity: Identity, token: str, require_verified_email: bool
) -> OrganizationMembership:
    invitation = await find_invitation(db, token)
    status = invitation_status(invitation)
    if status != "PENDING":
        messages = {
            "ACCEPTED": "This invitation has already been used.",
            "REVOKED": "This invitation was withdrawn. Ask for a new one.",
            "EXPIRED": "This invitation has expired. Ask for a new one.",
        }
        raise ConflictError(messages[status], code=f"invitation_{status.lower()}")

    if not identity.email or identity.email != invitation.email:
        raise ForbiddenError(
            f"This invitation is for {invitation.email}. Sign in with that email address to accept it.",
            code="invitation_email_mismatch",
        )
    if require_verified_email and not identity.email_verified:
        raise ForbiddenError("Verify your email address first, then open the link again.", code="email_not_verified")

    if await find_membership(db, user.id, invitation.organization_id) is not None:
        raise ConflictError("You're already a member of this company.", code="already_member")

    membership = OrganizationMembership(
        organization_id=invitation.organization_id,
        user_id=user.id,
        role=invitation.role,
        approval_limit_amount=invitation.approval_limit_amount,
        approval_limit_currency=invitation.approval_limit_currency,
    )
    db.add(membership)
    invitation.accepted_at = _now()
    invitation.accepted_by_id = user.id
    await db.flush()
    await record_audit(
        db,
        organization_id=invitation.organization_id,
        actor_user_id=user.id,
        action="invitation.accepted",
        entity_type="membership",
        entity_id=membership.id,
        details={"invitation_id": invitation.id, "role": str(invitation.role)},
    )
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise ConflictError("You're already a member of this company.", code="already_member") from None
    await db.refresh(membership, ["organization"])
    return membership
