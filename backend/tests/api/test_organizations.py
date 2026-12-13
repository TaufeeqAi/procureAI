from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import AuditEvent, MemberRole, OrganizationInvitation
from tests.conftest import OWNER, TEST_ORG_ID, Person, add_person, provider_token

ADMIN = Person(user_id="user-admin", subject="test|admin", email="admin@company-a.test", name="Asha Admin")
BUYER = Person(user_id="user-buyer", subject="test|buyer", email="buyer@company-a.test", name="Bina Buyer")
VIEWER = Person(user_id="user-viewer", subject="test|viewer", email="viewer@company-a.test", name="Vik Viewer")
INVITEE = Person(user_id="user-invitee", subject="test|invitee", email="ravi@supplier.test", name="Ravi Kumar")


async def _member_id(client: AsyncClient, user_id: str) -> str:
    members = (await client.get("/api/v1/organization/members")).json()
    return next(m["id"] for m in members if m["userId"] == user_id)


async def _invite(client: AsyncClient, email: str = INVITEE.email, role: str = "APPROVER", **extra) -> dict:
    response = await client.post("/api/v1/organization/invitations", json={"email": email, "role": role, **extra})
    assert response.status_code == 201, response.text
    return response.json()


# --- creating a company -------------------------------------------------------


async def test_anyone_signed_in_can_create_a_company_and_owns_it(client: AsyncClient, db_session: AsyncSession):
    founder = {"Authorization": f"Bearer {provider_token('test|founder', email='f@new.test', name='Fatima')}"}

    created = await client.post(
        "/api/v1/organizations", json={"name": "  Acme Gears  ", "gstin": "27aapfu0939f1zv"}, headers=founder
    )

    assert created.status_code == 201
    org = created.json()
    assert org["name"] == "Acme Gears"
    assert org["role"] == "OWNER"
    detail = (await client.get("/api/v1/organization", headers={**founder, "X-Organization-ID": org["id"]})).json()
    assert detail["gstin"] == "27AAPFU0939F1ZV"
    assert "manage_members" in detail["permissions"]
    # A new company starts empty.
    assert (await client.get("/api/v1/requisitions", headers=founder)).json() == []
    events = (await db_session.execute(select(AuditEvent.action))).scalars().all()
    assert events == []  # the test company's session can't see Acme's audit log


async def test_company_details_are_changed_by_admins_only(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)

    refused = await client.patch("/api/v1/organization", json={"name": "Hacked"}, headers=VIEWER.headers())
    changed = await client.patch("/api/v1/organization", json={"name": "Company A Pvt Ltd", "stateCode": "27"})

    assert refused.status_code == 403
    assert changed.status_code == 200
    assert changed.json()["name"] == "Company A Pvt Ltd"
    assert changed.json()["stateCode"] == "27"


# --- invitations --------------------------------------------------------------


async def test_invited_person_joins_with_the_role_and_limit_given(client: AsyncClient):
    created = await _invite(client, approvalLimit={"currency": "INR", "amount": 500000})
    token = created["token"]
    assert created["invitation"]["status"] == "PENDING"
    assert created["invitation"]["invitedByName"] == OWNER.name

    preview = await client.get(f"/api/v1/invitations/{token}", headers={"Authorization": ""})
    assert preview.status_code == 200
    assert preview.json()["organizationName"] == "Company A"
    assert preview.json()["role"] == "APPROVER"

    accepted = await client.post(f"/api/v1/invitations/{token}/accept", headers=INVITEE.headers())
    assert accepted.status_code == 200
    assert accepted.json()["id"] == TEST_ORG_ID
    assert accepted.json()["approvalLimit"] == {"currency": "INR", "amount": 500000}

    members = (await client.get("/api/v1/organization/members")).json()
    ravi = next(m for m in members if m["email"] == INVITEE.email)
    assert ravi["role"] == "APPROVER"
    assert (await client.get("/api/v1/organization/invitations")).json() == []

    again = await client.post(f"/api/v1/invitations/{token}/accept", headers=INVITEE.headers())
    assert again.status_code == 409
    assert again.json()["code"] == "invitation_accepted"


async def test_an_invitation_only_works_for_the_invited_email(client: AsyncClient):
    token = (await _invite(client))["token"]
    stranger = {"Authorization": f"Bearer {provider_token('test|stranger', email='someone@else.test')}"}
    unverified = {"Authorization": f"Bearer {INVITEE.token(email_verified=False)}"}

    wrong = await client.post(f"/api/v1/invitations/{token}/accept", headers=stranger)
    not_verified = await client.post(f"/api/v1/invitations/{token}/accept", headers=unverified)

    assert wrong.status_code == 403
    assert wrong.json()["code"] == "invitation_email_mismatch"
    assert not_verified.status_code == 403
    assert not_verified.json()["code"] == "email_not_verified"


async def test_withdrawn_and_expired_invitations_cannot_be_used(client: AsyncClient, db_session: AsyncSession):
    withdrawn = await _invite(client)
    assert (await client.delete(f"/api/v1/organization/invitations/{withdrawn['invitation']['id']}")).status_code == 204
    expired = await _invite(client, email="late@supplier.test")
    await db_session.execute(
        update(OrganizationInvitation)
        .where(OrganizationInvitation.id == expired["invitation"]["id"])
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db_session.commit()
    late = Person(user_id="user-late", subject="test|late", email="late@supplier.test", name="Late")

    used_withdrawn = await client.post(f"/api/v1/invitations/{withdrawn['token']}/accept", headers=INVITEE.headers())
    used_expired = await client.post(f"/api/v1/invitations/{expired['token']}/accept", headers=late.headers())
    unknown = await client.get("/api/v1/invitations/not-a-real-token")

    assert used_withdrawn.json()["code"] == "invitation_revoked"
    assert used_expired.json()["code"] == "invitation_expired"
    assert unknown.status_code == 404


async def test_inviting_the_same_email_again_replaces_the_old_link(client: AsyncClient):
    first = await _invite(client)
    second = await _invite(client, role="VIEWER")

    pending = (await client.get("/api/v1/organization/invitations")).json()
    old = await client.post(f"/api/v1/invitations/{first['token']}/accept", headers=INVITEE.headers())

    assert [i["id"] for i in pending] == [second["invitation"]["id"]]
    assert old.json()["code"] == "invitation_revoked"


async def test_members_cannot_be_invited_twice(client: AsyncClient):
    response = await client.post("/api/v1/organization/invitations", json={"email": OWNER.email, "role": "VIEWER"})

    assert response.status_code == 409
    assert response.json()["code"] == "already_member"


async def test_who_may_invite_whom(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, ADMIN, TEST_ORG_ID, MemberRole.ADMIN)
    await add_person(db_session, BUYER, TEST_ORG_ID, MemberRole.BUYER)

    buyer_invites = await client.post(
        "/api/v1/organization/invitations", json={"email": "x@y.test", "role": "VIEWER"}, headers=BUYER.headers()
    )
    admin_invites_owner = await client.post(
        "/api/v1/organization/invitations", json={"email": "x@y.test", "role": "OWNER"}, headers=ADMIN.headers()
    )
    admin_invites_approver = await client.post(
        "/api/v1/organization/invitations", json={"email": "x@y.test", "role": "APPROVER"}, headers=ADMIN.headers()
    )

    assert buyer_invites.status_code == 403
    assert buyer_invites.json()["code"] == "permission_denied"
    assert admin_invites_owner.status_code == 403
    assert admin_invites_owner.json()["code"] == "owner_required"
    assert admin_invites_approver.status_code == 201


# --- members ------------------------------------------------------------------


async def test_admin_sets_and_clears_an_approval_limit(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, BUYER, TEST_ORG_ID, MemberRole.BUYER)
    member_id = await _member_id(client, BUYER.user_id)

    promoted = await client.patch(
        f"/api/v1/organization/members/{member_id}",
        json={"role": "APPROVER", "approvalLimit": {"currency": "INR", "amount": 250000}},
    )
    unlimited = await client.patch(f"/api/v1/organization/members/{member_id}", json={"approvalLimit": None})
    role_only = await client.patch(f"/api/v1/organization/members/{member_id}", json={"role": "APPROVER"})

    assert promoted.json()["role"] == "APPROVER"
    assert promoted.json()["approvalLimit"] == {"currency": "INR", "amount": 250000}
    assert unlimited.json()["approvalLimit"] is None
    assert role_only.json()["approvalLimit"] is None
    actions = (await client.get("/api/v1/organization/audit-events")).json()
    assert [a["action"] for a in actions][:3] == ["member.updated"] * 3
    assert actions[0]["actorName"] == OWNER.name


async def test_a_company_always_keeps_an_owner(client: AsyncClient, db_session: AsyncSession):
    owner_id = await _member_id(client, OWNER.user_id)

    demote = await client.patch(f"/api/v1/organization/members/{owner_id}", json={"role": "ADMIN"})
    remove = await client.delete(f"/api/v1/organization/members/{owner_id}")
    assert demote.status_code == 409
    assert demote.json()["code"] == "last_owner"
    assert remove.status_code == 409

    await add_person(db_session, ADMIN, TEST_ORG_ID, MemberRole.ADMIN)
    admin_id = await _member_id(client, ADMIN.user_id)
    assert (await client.patch(f"/api/v1/organization/members/{admin_id}", json={"role": "OWNER"})).status_code == 200
    assert (await client.patch(f"/api/v1/organization/members/{owner_id}", json={"role": "ADMIN"})).status_code == 200


async def test_only_an_owner_can_change_or_remove_an_owner(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, ADMIN, TEST_ORG_ID, MemberRole.ADMIN)
    owner_id = await _member_id(client, OWNER.user_id)

    response = await client.delete(f"/api/v1/organization/members/{owner_id}", headers=ADMIN.headers())

    assert response.status_code == 403
    assert response.json()["code"] == "owner_required"


async def test_removed_members_lose_access(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)
    assert (await client.get("/api/v1/requisitions", headers=VIEWER.headers())).status_code == 200

    removed = await client.delete(f"/api/v1/organization/members/{await _member_id(client, VIEWER.user_id)}")

    assert removed.status_code == 204
    after = await client.get("/api/v1/requisitions", headers=VIEWER.headers())
    assert after.status_code == 403
    assert after.json()["code"] == "no_organization"


async def test_viewers_read_but_do_not_manage(client: AsyncClient, db_session: AsyncSession):
    await add_person(db_session, VIEWER, TEST_ORG_ID, MemberRole.VIEWER)

    members = await client.get("/api/v1/organization/members", headers=VIEWER.headers())
    invitations = await client.get("/api/v1/organization/invitations", headers=VIEWER.headers())
    chat = await client.post("/api/v1/ai/chat", json={"message": "hi"}, headers=VIEWER.headers())

    assert members.status_code == 200
    assert next(m for m in members.json() if m["isYou"])["role"] == "VIEWER"
    assert invitations.status_code == 403
    assert chat.status_code == 403
