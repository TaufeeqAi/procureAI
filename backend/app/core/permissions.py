"""What each role may do in a company.

| Role     | Read | Run AI | Source | Approve (within limit) | Members | Company settings |
|----------|------|--------|--------|------------------------|---------|------------------|
| Owner    | yes  | yes    | yes    | yes                    | yes     | yes              |
| Admin    | yes  | yes    | yes    | yes                    | yes     | yes              |
| Buyer    | yes  | yes    | yes    |                        |         |                  |
| Approver | yes  | yes    | yes    | yes                    |         |                  |
| Viewer   | yes  |        |        |                        |         |                  |

Source covers creating and editing requisitions and suppliers, sending RFQs,
uploading files and marking quotes reviewed.

Only an Owner can make someone an Owner, and a company always keeps at
least one Owner (app/services/organization_service.py). Billing, when it
comes, will be Owner only.
"""

import enum

from app.models.organization import MemberRole


class Permission(enum.StrEnum):
    READ = "read"
    RUN_AI = "run_ai"
    SOURCE = "source"
    APPROVE = "approve"
    MANAGE_MEMBERS = "manage_members"
    MANAGE_COMPANY = "manage_company"


ROLE_PERMISSIONS: dict[MemberRole, frozenset[Permission]] = {
    MemberRole.OWNER: frozenset(Permission),
    MemberRole.ADMIN: frozenset(Permission),
    MemberRole.BUYER: frozenset({Permission.READ, Permission.RUN_AI, Permission.SOURCE}),
    MemberRole.APPROVER: frozenset({Permission.READ, Permission.RUN_AI, Permission.SOURCE, Permission.APPROVE}),
    MemberRole.VIEWER: frozenset({Permission.READ}),
}


def role_allows(role: MemberRole | str, permission: Permission) -> bool:
    return permission in ROLE_PERMISSIONS.get(MemberRole(role), frozenset())


def permissions_for(role: MemberRole | str) -> list[str]:
    return sorted(p.value for p in ROLE_PERMISSIONS.get(MemberRole(role), frozenset()))
