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
