"""
Tests run against a real Postgres database, the engine production uses, so
they cover native enum types, JSON columns, constraints and the Alembic
migrations themselves.

The database comes from TEST_DATABASE_URL (default: the docker-compose
Postgres on localhost, database `procurement_ai_test`) and is created if
missing. Its name must end in `_test`: the suite drops and recreates the
schema, and this rule keeps a mistyped URL from wiping a real database.

Locally: `docker compose up -d postgres`, then `pytest`. Tests that don't use
the `db_session` or `client` fixtures (the calculation tests, for example)
run without a database.
"""

import os
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://procurement:procurement@localhost:5432/procurement_ai_test"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)

# Set before anything imports app.core.config, because `get_settings()` is
# cached on first use. Real environment variables also beat a developer's
# backend/.env, so a local production-like .env can't leak into the tests.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["ENVIRONMENT"] = "test"
os.environ["DEBUG"] = "false"
os.environ["SENTRY_DSN"] = ""
# Sign-in: provider tokens are signed with a key made here (see
# `provider_token`), so no login provider is contacted.
TEST_ISSUER = "https://auth.procurenix.test"
os.environ["AUTH_ISSUER"] = TEST_ISSUER
os.environ["AUTH_AUDIENCE"] = TEST_ISSUER
os.environ["AUTH_JWKS_URL"] = ""
os.environ["DEMO_MODE"] = "true"
os.environ["DEMO_SESSION_SECRET"] = "test-only-demo-secret-0123456789abcdef"

from contextlib import asynccontextmanager  # noqa: E402
from dataclasses import dataclass  # noqa: E402
from datetime import UTC, datetime, timedelta  # noqa: E402

import jwt  # noqa: E402
import psycopg  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from alembic.config import Config  # noqa: E402
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

import app.models  # noqa: E402, F401  (registers every table on Base.metadata)
from alembic import command  # noqa: E402
from app.core import database as app_database  # noqa: E402
from app.core.auth import TokenVerifier, get_token_verifier  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limit import get_ai_rate_limiter, get_demo_session_limiter, reset_named_limits  # noqa: E402
from app.core.tenancy import set_session_organization  # noqa: E402
from app.main import app  # noqa: E402
from app.models.organization import MemberRole, Organization, OrganizationMembership  # noqa: E402
from app.models.user import User  # noqa: E402
from app.services.organization_service import ensure_demo_identity  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _libpq_url(database: str | None = None) -> str:
    """The test database URL in the form psycopg accepts, optionally for another database."""
    url = make_url(get_settings().sync_database_url).set(drivername="postgresql")
    if database is not None:
        url = url.set(database=database)
    return url.render_as_string(hide_password=False)


def _alembic_config() -> Config:
    # No ini file: env.py would otherwise apply alembic.ini's logging setup,
    # which disables the app's loggers for the rest of the session.
    config = Config()
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    return config


@pytest.fixture(scope="session")
def migrated_database() -> str:
    """An empty schema built by the real migrations, once per session. The
    migrations run up, down to nothing, then up again, so every downgrade
    is exercised too."""
    name = make_url(TEST_DATABASE_URL).database or ""
    if not name.endswith("_test"):
        raise pytest.UsageError(
            f"TEST_DATABASE_URL names database '{name}'. The test suite drops every table, "
            "so it only runs against a database whose name ends in '_test'."
        )

    try:
        with psycopg.connect(_libpq_url("postgres"), autocommit=True, connect_timeout=10) as admin:
            if admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone() is None:
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    except psycopg.OperationalError as exc:
        raise pytest.UsageError(
            f"Can't reach the test Postgres ({exc}). Start it with `docker compose up -d postgres`, "
            "or set TEST_DATABASE_URL."
        ) from exc

    with psycopg.connect(_libpq_url(), autocommit=True) as conn:
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")

    config = _alembic_config()
    command.upgrade(config, "head")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    return TEST_DATABASE_URL


_ALL_TABLES = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)

# --- sign-in ---------------------------------------------------------------

_SIGNING_KEY = Ed25519PrivateKey.generate()
TEST_VERIFIER = TokenVerifier(get_settings(), provider_key=lambda _token: _SIGNING_KEY.public_key())


def provider_token(
    subject: str,
    *,
    email: str | None = None,
    name: str | None = None,
    email_verified: bool = True,
    issuer: str = TEST_ISSUER,
    audience: str = TEST_ISSUER,
    expires_in: timedelta = timedelta(minutes=15),
    key: Ed25519PrivateKey = _SIGNING_KEY,
) -> str:
    """A token as the login provider would sign it."""
    now = datetime.now(UTC)
    claims = {"iss": issuer, "aud": audience, "sub": subject, "iat": now, "exp": now + expires_in}
    if email is not None:
        claims |= {"email": email, "emailVerified": email_verified}
    if name is not None:
        claims["name"] = name
    return jwt.encode(claims, key, algorithm="EdDSA")


@dataclass(frozen=True)
class Person:
    """A signed-in test user."""

    user_id: str
    subject: str
    email: str
    name: str

    def token(self, **kwargs) -> str:
        return provider_token(self.subject, email=self.email, name=self.name, **kwargs)

    def headers(self, organization_id: str | None = None) -> dict[str, str]:
        headers = {"Authorization": f"Bearer {self.token()}"}
        if organization_id is not None:
            headers["X-Organization-ID"] = organization_id
        return headers


TEST_ORG_ID = "org-test"
OWNER = Person(user_id="user-owner", subject="test|owner", email="owner@company-a.test", name="Olivia Owner")


async def add_person(
    session: AsyncSession,
    person: Person,
    organization_id: str | None = None,
    role: MemberRole = MemberRole.OWNER,
    *,
    approval_limit: float | None = None,
) -> None:
    """Create `person`'s user and, given a company, their membership in it."""
    if await session.get(User, person.user_id) is None:
        session.add(User(id=person.user_id, name=person.name, email=person.email, auth_subject=person.subject))
        await session.flush()
    if organization_id is not None:
        session.add(
            OrganizationMembership(
                organization_id=organization_id,
                user_id=person.user_id,
                role=role,
                approval_limit_amount=approval_limit,
            )
        )
    await session.commit()


# --- database ----------------------------------------------------------------


@pytest_asyncio.fixture
async def test_engine(migrated_database: str):
    # One small pool per test: connections belong to the test's event loop.
    engine = create_async_engine(migrated_database, pool_size=3, max_overflow=5)
    yield engine
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_ALL_TABLES} RESTART IDENTITY CASCADE"))
    await engine.dispose()
    # The app's own pool may hold connections opened on this test's event
    # loop; the next test runs on a new loop.
    await app_database.engine.dispose()


@pytest_asyncio.fixture
async def session_factory(test_engine):
    return async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False, autoflush=False)


@pytest_asyncio.fixture
async def company_session(session_factory):
    """Opens a session scoped to one company, as the API's would be:
    `async with company_session("org-b") as session: ...`."""

    @asynccontextmanager
    async def open_session(organization_id: str):
        async with session_factory() as session:
            await set_session_organization(session, organization_id)
            yield session

    return open_session


@pytest_asyncio.fixture
async def db_session(session_factory) -> AsyncGenerator[AsyncSession, None]:
    """A session scoped to the test company ("Company A", owned by OWNER),
    for setting up data. Commits are real; every table is emptied after
    the test. The Demo Company exists too, as after the migration."""
    async with session_factory() as setup:
        await ensure_demo_identity(setup)
        setup.add(Organization(id=TEST_ORG_ID, name="Company A"))
        await setup.flush()
        await add_person(setup, OWNER, TEST_ORG_ID, MemberRole.OWNER)

    async with session_factory() as session:
        await set_session_organization(session, TEST_ORG_ID)
        yield session


@pytest_asyncio.fixture
async def client(db_session: AsyncSession, session_factory) -> AsyncGenerator[AsyncClient, None]:
    """The API, signed in as OWNER of Company A. Each request gets its own
    database session, as in production."""

    async def per_request_db():
        async with session_factory() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = per_request_db
    app.dependency_overrides[get_token_verifier] = lambda: TEST_VERIFIER

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test", headers=OWNER.headers()) as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _fresh_rate_limits() -> Iterator[None]:
    """Each test starts with an unused AI and demo-session allowance."""
    get_ai_rate_limiter().reset()
    get_demo_session_limiter().reset()
    reset_named_limits()
    yield
