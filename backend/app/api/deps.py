"""
Shared route dependencies: the database session, who is calling, and which
company the request acts in.

- `CurrentIdentity`: a valid token (app/core/auth.py). Enough for /me and
  for creating or joining a company.
- `CurrentUser`: our user record for that identity, created on first
  sign-in.
- `CurrentOrg`: the company the request acts in, and the caller's role in
  it. Resolving it scopes the database session to that company
  (app/core/tenancy.py), so every query after it sees only that company's
  rows. Business routers get it at include time (app/api/router.py), which
  makes it run before anything else on those routes.

The company comes from the `X-Organization-ID` header, or is the caller's
first company when the header is absent. Demo sessions always act in the
Demo Company.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import Identity, TokenVerifier, get_token_verifier
from app.core.config import get_settings
from app.core.database import get_db
from app.core.exceptions import ForbiddenError, NotAuthenticatedError, ServiceUnavailableError
from app.core.permissions import Permission, role_allows
from app.core.rate_limit import check_named_limit, client_ip
from app.core.tenancy import set_session_organization
from app.models.organization import (
    DEMO_ORGANIZATION_ID,
    DEMO_USER_ID,
    MemberRole,
    Organization,
    OrganizationMembership,
    UserStatus,
)
from app.models.user import User
from app.services import organization_service

ORGANIZATION_HEADER = "X-Organization-ID"

DbSession = Annotated[AsyncSession, Depends(get_db)]

# auto_error=False: a missing token gets our own 401 body, not FastAPI's.
_bearer = HTTPBearer(auto_error=False, description="A Neon Auth token, or a demo session from POST /auth/demo.")


async def get_identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
) -> Identity:
    if credentials is None or not credentials.credentials.strip():
        raise NotAuthenticatedError()
    identity = await verifier.verify(credentials.credentials.strip())
    request.state.identity = identity
    return identity


CurrentIdentity = Annotated[Identity, Depends(get_identity)]


async def get_current_user(db: DbSession, identity: CurrentIdentity) -> User:
    if identity.is_demo:
        user = await db.get(User, DEMO_USER_ID)
        if user is None:
            raise ServiceUnavailableError("The demo isn't set up on this server.", code="demo_unavailable")
    else:
        user = await organization_service.get_or_create_user(db, identity)
    if user.status == UserStatus.DISABLED:
        raise ForbiddenError("This account has been disabled.", code="account_disabled")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


@dataclass(frozen=True)
class OrgContext:
    """The company a request acts in, and who is acting."""

    user: User
    identity: Identity
    membership: OrganizationMembership

    @property
    def organization(self) -> Organization:
        return self.membership.organization

    @property
    def organization_id(self) -> str:
        return self.membership.organization_id

    @property
    def role(self) -> MemberRole:
        return MemberRole(self.membership.role)

    @property
    def is_demo(self) -> bool:
        return self.identity.is_demo

    def can(self, permission: Permission) -> bool:
        return role_allows(self.role, permission)


async def get_org_context(request: Request, db: DbSession, identity: CurrentIdentity, user: CurrentUser) -> OrgContext:
    if identity.is_demo:
        requested = DEMO_ORGANIZATION_ID
    else:
        requested = request.headers.get(ORGANIZATION_HEADER, "").strip() or None

    membership = await organization_service.find_membership(db, user.id, requested)
    if membership is None:
        if requested is not None:
            raise ForbiddenError("You're not a member of this company.", code="not_a_member")
        raise ForbiddenError("Create a company or accept an invitation first.", code="no_organization")

    await set_session_organization(db, membership.organization_id)
    # Signed-in people get their own AI allowance; demo visitors share
    # theirs per network, since anyone can start a demo session.
    request.state.rate_limit_key = None if identity.is_demo else f"user:{user.id}"
    return OrgContext(user=user, identity=identity, membership=membership)


CurrentOrg = Annotated[OrgContext, Depends(get_org_context)]


def require(permission: Permission):
    """Dependency: the current company context, if the caller's role allows
    `permission`; 403 otherwise."""

    async def check(ctx: CurrentOrg) -> OrgContext:
        if not ctx.can(permission):
            raise ForbiddenError(
                f"Your role ({ctx.role.value.title()}) doesn't allow this.", code="permission_denied"
            )
        return ctx

    check.__name__ = f"require_{permission.value}"
    return Depends(check)


def require_signed_in_person(identity: CurrentIdentity) -> Identity:
    """Dependency for actions a demo session may not take."""
    if identity.is_demo:
        raise ForbiddenError("Sign up to do this; the demo is shared and read-mostly.", code="demo_not_allowed")
    return identity


async def _check_sourcing(request: Request, ctx: Annotated[OrgContext, require(Permission.SOURCE)]) -> OrgContext:
    """Sourcing changes. Demo visitors share one company, so their changes
    are also limited per network."""
    if ctx.is_demo:
        check_named_limit(
            "demo_write",
            get_settings().demo_write_rate_limit,
            f"ip:{client_ip(request)}",
            "Too many changes to the demo from your network.",
        )
    return ctx


# Creating and editing requisitions, suppliers and RFQs.
Sourcing = Annotated[OrgContext, Depends(_check_sourcing)]
