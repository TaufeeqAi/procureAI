"""Sign-in endpoints that need no company: demo sessions and /me."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.deps import CurrentIdentity, CurrentUser, DbSession
from app.core.auth import TokenVerifier, get_token_verifier
from app.core.config import get_settings
from app.core.exceptions import ForbiddenError
from app.core.rate_limit import limit_demo_sessions
from app.models.organization import DEMO_ORGANIZATION_ID
from app.schemas.organization import DemoSession, Me, OrganizationSummary, UserSummary, role_name
from app.services import organization_service
from app.services.serializers import approval_limit

router = APIRouter(tags=["auth"])


@router.post(
    "/auth/demo",
    response_model=DemoSession,
    response_model_by_alias=True,
    dependencies=[Depends(limit_demo_sessions)],
)
async def start_demo_session(
    db: DbSession, verifier: Annotated[TokenVerifier, Depends(get_token_verifier)]
) -> DemoSession:
    """Start a "Try the demo" session: a token for the shared demo user in
    the Demo Company. No account needed."""
    if not get_settings().demo_mode:
        raise ForbiddenError("The demo is turned off on this server.", code="demo_disabled")
    await organization_service.ensure_demo_identity(db)
    token, expires_at = verifier.issue_demo_token()
    return DemoSession(token=token, expires_at=expires_at, organization_id=DEMO_ORGANIZATION_ID)


@router.get("/me", response_model=Me, response_model_by_alias=True)
async def get_me(db: DbSession, identity: CurrentIdentity, user: CurrentUser) -> Me:
    """Who is signed in, and the companies they belong to. An empty
    `organizations` list means they still need to create or join one."""
    memberships = await organization_service.list_user_memberships(db, user.id)
    if identity.is_demo:
        memberships = [m for m in memberships if m.organization_id == DEMO_ORGANIZATION_ID]
    return Me(
        user=UserSummary(id=user.id, name=user.name, email=user.email),
        is_demo=identity.is_demo,
        organizations=[
            OrganizationSummary(
                id=m.organization_id,
                name=m.organization.name,
                is_demo=m.organization.is_demo,
                role=role_name(m.role),
                approval_limit=approval_limit(m),
            )
            for m in memberships
        ],
    )
