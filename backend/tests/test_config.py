import pytest
from pydantic import ValidationError

from app.core.config import Settings

LOCAL_URL = "postgresql+asyncpg://procurement:procurement@localhost:5432/procurement_ai"


def _settings(database_url: str) -> Settings:
    return Settings(_env_file=None, database_url=database_url)


def test_local_url_is_unchanged():
    settings = _settings(LOCAL_URL)

    assert settings.database_url == LOCAL_URL
    assert settings.sync_database_url == ("postgresql+psycopg://procurement:procurement@localhost:5432/procurement_ai")


def test_neon_url_pasted_as_is_works_for_both_drivers():
    settings = _settings(
        "postgresql://user:p%40ss@ep-cool-1.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    )

    assert settings.database_url == (
        "postgresql+asyncpg://user:p%40ss@ep-cool-1.ap-southeast-1.aws.neon.tech/neondb?ssl=require"
    )
    assert settings.sync_database_url == (
        "postgresql+psycopg://user:p%40ss@ep-cool-1.ap-southeast-1.aws.neon.tech/neondb?sslmode=require"
    )


def test_postgres_scheme_alias_is_accepted():
    settings = _settings("postgres://user:pw@db.example.com:5432/app")

    assert settings.database_url == "postgresql+asyncpg://user:pw@db.example.com:5432/app"


PRODUCTION = {
    "_env_file": None,
    "environment": "production",
    "debug": False,
    "gemini_api_key": "key",
    "database_url": "postgresql://user:pw@ep-cool-1.neon.tech/neondb?sslmode=require",
    "cors_origins_raw": "https://procurenixai.vercel.app",
    "auth_jwks_url": "https://auth.example.com/.well-known/jwks.json",
    "auth_issuer": "https://auth.example.com",
    "demo_mode": True,
    "demo_session_secret": "s" * 48,
}


def test_complete_production_config_starts():
    assert Settings(**PRODUCTION).is_production


@pytest.mark.parametrize(
    ("override", "problem"),
    [
        ({"debug": True}, "DEBUG must be false"),
        ({"gemini_api_key": None, "groq_api_key": None}, "GEMINI_API_KEY or GROQ_API_KEY"),
        ({"database_url": LOCAL_URL}, "DATABASE_URL points at this machine"),
        ({"cors_origins_raw": "http://localhost:3000"}, "CORS_ORIGINS_RAW"),
        ({"auth_jwks_url": None}, "AUTH_JWKS_URL and AUTH_ISSUER"),
        ({"auth_issuer": None}, "AUTH_JWKS_URL and AUTH_ISSUER"),
        ({"demo_session_secret": None}, "DEMO_SESSION_SECRET"),
        ({"demo_session_secret": "too-short"}, "DEMO_SESSION_SECRET"),
        ({"storage_backend": "local"}, "STORAGE_BACKEND=local"),
        ({"email_provider": "console"}, "EMAIL_PROVIDER=console"),
        ({"cron_secret": "short"}, "CRON_SECRET"),
        ({"cors_origins_raw": "http://localhost:3000", "frontend_url": None}, "FRONTEND_URL"),
    ],
)
def test_unsafe_production_config_refuses_to_start(override, problem):
    with pytest.raises(ValidationError, match=problem):
        Settings(**{**PRODUCTION, **override})


def test_demo_secret_is_not_needed_with_the_demo_off():
    assert Settings(**{**PRODUCTION, "demo_mode": False, "demo_session_secret": None}).is_production


def test_development_config_is_not_checked():
    settings = Settings(**{**PRODUCTION, "environment": "development", "debug": True, "gemini_api_key": None})

    assert not settings.is_production


def test_invalid_rate_limit_is_rejected():
    with pytest.raises(ValidationError, match="Invalid rate limit"):
        Settings(_env_file=None, ai_rate_limit_per_ip="lots")


def test_email_and_storage_settings_must_come_together():
    with pytest.raises(ValidationError, match="RESEND_API_KEY and EMAIL_FROM"):
        Settings(_env_file=None, email_provider="resend")
    with pytest.raises(ValidationError, match="S3_ENDPOINT_URL"):
        Settings(_env_file=None, storage_backend="s3")


def test_email_and_storage_are_off_in_production_unless_chosen():
    settings = Settings(**PRODUCTION)

    assert settings.email_mode == "none"
    assert settings.storage_mode == "none"
    assert settings.public_frontend_url == "https://procurenixai.vercel.app"
    assert Settings(_env_file=None).email_mode == "console"
