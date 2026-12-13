from datetime import timedelta

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.organization import DEMO_ORGANIZATION_ID, UserStatus
from app.models.user import User
from tests.conftest import OWNER, TEST_ISSUER, TEST_ORG_ID, provider_token

REQUISITIONS = "/api/v1/requisitions"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_a_request_without_a_token_is_refused(client: AsyncClient):
    response = await client.get(REQUISITIONS, headers={"Authorization": ""})

    assert response.status_code == 401
    assert response.json()["code"] == "not_authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


async def test_tokens_that_are_not_ours_are_refused(client: AsyncClient):
    other_key = Ed25519PrivateKey.generate()
    bad_tokens = {
        "garbage": "not-a-jwt",
        "other issuer": provider_token("x", issuer="https://evil.example"),
        "other audience": provider_token("x", audience="https://someone-else.example"),
        "other key": provider_token("x", key=other_key),
        # A shared-secret token claiming to be from the provider.
        "symmetric": jwt.encode({"iss": TEST_ISSUER, "aud": TEST_ISSUER, "sub": "x", "exp": 9999999999}, "s" * 32),
        "provider claiming a demo subject": provider_token("demo:123"),
    }
    for label, token in bad_tokens.items():
        response = await client.get(REQUISITIONS, headers=_bearer(token))
        assert response.status_code == 401, label


async def test_an_expired_token_asks_to_sign_in_again(client: AsyncClient):
    token = OWNER.token(expires_in=timedelta(minutes=-5))

    response = await client.get(REQUISITIONS, headers=_bearer(token))

    assert response.status_code == 401
    assert response.json()["code"] == "session_expired"


async def test_me_lists_the_callers_companies(client: AsyncClient):
    body = (await client.get("/api/v1/me")).json()

    assert body["user"] == {"id": OWNER.user_id, "name": OWNER.name, "email": OWNER.email}
    assert body["isDemo"] is False
    assert body["organizations"] == [
        {"id": TEST_ORG_ID, "name": "Company A", "isDemo": False, "role": "OWNER", "approvalLimit": None}
    ]


async def test_first_sign_in_creates_the_user_with_no_company(client: AsyncClient, db_session: AsyncSession):
    token = provider_token("test|newcomer", email="New.Comer@Example.com", name="New Comer")

    me = await client.get("/api/v1/me", headers=_bearer(token))
    data = await client.get(REQUISITIONS, headers=_bearer(token))

    assert me.status_code == 200
    assert me.json()["organizations"] == []
    assert me.json()["user"]["email"] == "new.comer@example.com"
    assert data.status_code == 403
    assert data.json()["code"] == "no_organization"
    users = (await db_session.execute(select(User).where(User.auth_subject == "test|newcomer"))).scalars().all()
    assert [user.name for user in users] == ["New Comer"]


async def test_a_disabled_account_is_refused(client: AsyncClient, db_session: AsyncSession):
    user = await db_session.get(User, OWNER.user_id)
    user.status = UserStatus.DISABLED
    await db_session.commit()

    response = await client.get(REQUISITIONS)

    assert response.status_code == 403
    assert response.json()["code"] == "account_disabled"


async def test_a_company_you_dont_belong_to_is_refused(client: AsyncClient):
    response = await client.get(REQUISITIONS, headers=OWNER.headers("org-someone-else"))

    assert response.status_code == 403
    assert response.json()["code"] == "not_a_member"


async def test_demo_session_acts_in_the_demo_company_only(client: AsyncClient):
    session = await client.post("/api/v1/auth/demo", headers={"Authorization": ""})
    assert session.status_code == 200
    token = session.json()["token"]
    assert session.json()["organizationId"] == DEMO_ORGANIZATION_ID

    me = (await client.get("/api/v1/me", headers=_bearer(token))).json()
    assert me["isDemo"] is True
    assert me["user"]["name"] == "Demo User"
    assert [org["id"] for org in me["organizations"]] == [DEMO_ORGANIZATION_ID]

    # Naming another company changes nothing: the demo stays in the demo.
    org = await client.get("/api/v1/organization", headers={**_bearer(token), "X-Organization-ID": TEST_ORG_ID})
    assert org.json()["id"] == DEMO_ORGANIZATION_ID
    assert org.json()["role"] == "APPROVER"


async def test_demo_session_cannot_create_or_join_companies_or_manage_people(client: AsyncClient):
    token = (await client.post("/api/v1/auth/demo")).json()["token"]
    headers = _bearer(token)

    created = await client.post("/api/v1/organizations", json={"name": "Mine now"}, headers=headers)
    joined = await client.post("/api/v1/invitations/some-token/accept", headers=headers)
    invited = await client.post(
        "/api/v1/organization/invitations", json={"email": "a@b.co", "role": "VIEWER"}, headers=headers
    )

    assert created.status_code == 403
    assert created.json()["code"] == "demo_not_allowed"
    assert joined.status_code == 403
    assert invited.status_code == 403


async def test_a_tampered_demo_session_is_refused(client: AsyncClient):
    token = (await client.post("/api/v1/auth/demo")).json()["token"]
    forged = jwt.encode(
        {**jwt.decode(token, options={"verify_signature": False}), "sub": "demo:other"}, "guessed-secret-" * 3
    )

    response = await client.get(REQUISITIONS, headers=_bearer(forged))

    assert response.status_code == 401
