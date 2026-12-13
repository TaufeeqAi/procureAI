from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import create_engine

import app.models  # noqa: F401  (registers every table on Base.metadata)
from app.core.config import get_settings
from app.core.database import Base


def test_migrations_match_the_models(migrated_database: str):
    """A model changed without a migration fails here, not on the next deploy."""
    engine = create_engine(get_settings().sync_database_url)
    try:
        with engine.connect() as connection:
            differences = compare_metadata(MigrationContext.configure(connection), Base.metadata)
    finally:
        engine.dispose()

    assert differences == [], "Run `alembic revision --autogenerate`; models and migrations differ."
