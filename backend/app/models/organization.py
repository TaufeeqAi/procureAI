"""
Companies, the people in them, and what each person may do.

Every business row (requisitions, quotes, suppliers and the rest) belongs
to exactly one company through `OrgScoped.organization_id`. Two layers keep
companies apart:

1. app/core/tenancy.py adds `organization_id = <current company>` to every
   ORM query and stamps it on every new row.
2. Postgres row-level security (see the migration that added this module)
   hides other companies' rows even from raw SQL.

Roles and approval limits live here, not in the login provider, so moving
to another provider only means moving identities.
"""

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Boolean, DateTime, Enum, Float, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, utc_now

if TYPE_CHECKING:
    from app.models.user import User

# The company that holds the public demo's data, and the shared identity
# every "Try the demo" visitor uses. Both are created by migration.
DEMO_ORGANIZATION_ID = "org-demo"
DEMO_USER_ID = "user-demo"


class OrganizationKind(enum.StrEnum):
    BUYER = "BUYER"
    SUPPLIER = "SUPPLIER"
    BOTH = "BOTH"


class MemberRole(enum.StrEnum):
    """What a member may do in one company. See app/core/permissions.py."""

    OWNER = "OWNER"
    ADMIN = "ADMIN"
    BUYER = "BUYER"
    APPROVER = "APPROVER"
    VIEWER = "VIEWER"


class UserStatus(enum.StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class OrgScoped:
    """Mixin for every table whose rows belong to one company."""

    organization_id: Mapped[str] = mapped_column(String(36), ForeignKey("organizations.id"), index=True)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[OrganizationKind] = mapped_column(Enum(OrganizationKind), default=OrganizationKind.BUYER)
    # Needed for GST on purchase orders (Milestone 10); optional until then.
    gstin: Mapped[str | None] = mapped_column(String(15), nullable=True)
    state_code: Mapped[str | None] = mapped_column(String(2), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    memberships: Mapped[list["OrganizationMembership"]] = relationship(back_populates="organization")


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[MemberRole] = mapped_column(Enum(MemberRole))
    # The largest purchase this member may approve, in `approval_limit_currency`.
    # Empty means no limit.
    approval_limit_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    approval_limit_currency: Mapped[str] = mapped_column(String(3), default="INR")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    organization: Mapped[Organization] = relationship(back_populates="memberships")
    user: Mapped["User"] = relationship()


class OrganizationInvitation(Base):
    """An invitation to join a company. The link holds a random token; only
    its SHA-256 hash is stored, so a database leak can't be used to join."""

    __tablename__ = "organization_invitations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    organization_id: Mapped[str] = mapped_column(ForeignKey("organizations.id"), index=True)
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[MemberRole] = mapped_column(Enum(MemberRole))
    approval_limit_amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    approval_limit_currency: Mapped[str] = mapped_column(String(3), default="INR")
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    organization: Mapped[Organization] = relationship()
    invited_by: Mapped["User"] = relationship(foreign_keys=[invited_by_id])


class AuditEvent(OrgScoped, Base):
    """Who did what to which record, and when. Written by the API, never
    updated."""

    __tablename__ = "audit_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(50))
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)

    actor: Mapped["User | None"] = relationship()
