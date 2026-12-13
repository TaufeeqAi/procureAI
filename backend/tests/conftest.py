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

import psycopg  # noqa: E402
import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from alembic.config import Config  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from psycopg import sql  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

import app.models  # noqa: E402, F401  (registers every table on Base.metadata)
from alembic import command  # noqa: E402
from app.core import database as app_database  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import Base, get_db  # noqa: E402
from app.core.rate_limit import get_ai_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402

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


@pytest_asyncio.fixture
async def db_session(migrated_database: str) -> AsyncGenerator[AsyncSession, None]:
    """A session on the test database. Commits are real; every table is
    emptied after the test."""
    engine = create_async_engine(migrated_database, poolclass=NullPool)
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

    async with session_factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {_ALL_TABLES} RESTART IDENTITY CASCADE"))
    await engine.dispose()
    # The app's own pool may hold connections opened on this test's event
    # loop; the next test runs on a new loop.
    await app_database.engine.dispose()


@pytest_asyncio.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture(autouse=True)
def _fresh_rate_limits() -> Iterator[None]:
    """Each test starts with an unused AI allowance."""
    get_ai_rate_limiter().reset()
    yield
