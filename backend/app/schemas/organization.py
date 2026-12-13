from datetime import datetime
from typing import Literal

from pydantic import Field, field_validator

from app.models.organization import MemberRole
from app.schemas.common import CamelModel, Money

MemberRoleName = Literal["OWNER", "ADMIN", "BUYER", "APPROVER", "VIEWER"]
LimitCurrency = Literal["INR", "USD", "EUR"]


class ApprovalLimitIn(CamelModel):
    currency: LimitCurrency = "INR"
    amount: float = Field(ge=0, le=1e13)


class DemoSession(CamelModel):
    token: str
    expires_at: datetime
    organization_id: str


class UserSummary(CamelModel):
    id: str
    name: str
    email: str | None = None


class OrganizationSummary(CamelModel):
    id: str
    name: str
    is_demo: bool
    role: MemberRoleName
    approval_limit: Money | None = None


class Me(CamelModel):
    user: UserSummary
    is_demo: bool
    organizations: list[OrganizationSummary]


class OrganizationDetail(CamelModel):
    id: str
    name: str
    kind: str
    gstin: str | None = None
    state_code: str | None = None
    is_demo: bool
    created_at: datetime
    role: MemberRoleName
    permissions: list[str]
    approval_limit: Money | None = None


_GSTIN_PATTERN = r"^[0-9]{2}[A-Z0-9]{13}$"


class OrganizationCreate(CamelModel):
    name: str = Field(min_length=2, max_length=200)
    gstin: str | None = Field(default=None, pattern=_GSTIN_PATTERN)
    state_code: str | None = Field(default=None, pattern=r"^[0-9]{2}$")

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Enter the company's name.")
        return value

    @field_validator("gstin", mode="before")
    @classmethod
    def _upper(cls, value: str | None) -> str | None:
        return (value.strip().upper() or None) if isinstance(value, str) else value


class OrganizationUpdate(CamelModel):
    """Only the fields sent are changed; send `null` to clear GSTIN or state."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    gstin: str | None = Field(default=None, pattern=_GSTIN_PATTERN)
    state_code: str | None = Field(default=None, pattern=r"^[0-9]{2}$")

    @field_validator("name")
    @classmethod
    def _strip(cls, value: str | None) -> str | None:
        return value.strip() if isinstance(value, str) else value

    @field_validator("gstin", mode="before")
    @classmethod
    def _upper(cls, value: str | None) -> str | None:
        return (value.strip().upper() or None) if isinstance(value, str) else value


class Member(CamelModel):
    id: str
    user_id: str
    name: str
    email: str | None = None
    role: MemberRoleName
    approval_limit: Money | None = None
    joined_at: datetime
    is_you: bool


class MemberUpdate(CamelModel):
    """Send `role`, `approvalLimit`, or both. `approvalLimit: null` removes
    the limit; leaving it out keeps the current one."""

    role: MemberRoleName | None = None
    approval_limit: ApprovalLimitIn | None = None


class Invitation(CamelModel):
    id: str
    email: str
    role: MemberRoleName
    approval_limit: Money | None = None
    invited_by_name: str | None = None
    created_at: datetime
    expires_at: datetime
    status: Literal["PENDING", "ACCEPTED", "REVOKED", "EXPIRED"]


# Deliberately loose: the invitee proves the address by signing in with it.
_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class InvitationCreate(CamelModel):
    email: str = Field(max_length=320, pattern=_EMAIL_PATTERN)
    role: MemberRoleName
    approval_limit: ApprovalLimitIn | None = None


class InvitationCreated(CamelModel):
    invitation: Invitation
    # Shown once; only its hash is stored. The frontend turns it into
    # `<site>/invite/<token>`.
    token: str


class InvitationPreview(CamelModel):
    organization_name: str
    email: str
    role: MemberRoleName
    invited_by_name: str | None = None
    expires_at: datetime
    status: Literal["PENDING", "ACCEPTED", "REVOKED", "EXPIRED"]


class AuditEventOut(CamelModel):
    id: str
    action: str
    entity_type: str
    entity_id: str | None = None
    actor_name: str | None = None
    details: dict
    created_at: datetime


def role_name(role: MemberRole | str) -> MemberRoleName:
    return MemberRole(role).value  # type: ignore[return-value]
