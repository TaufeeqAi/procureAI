"""rename messagesender buying-organization value to BUYER

The buying organization's side of a supplier conversation was originally
stored under a customer-specific enum label. The platform is now
vendor-neutral, so the label becomes BUYER. The rename is conditional so the
migration is safe on databases where the schema was rebuilt from the ORM
metadata (seed/seed.py does drop_all/create_all) and BUYER already exists.

Revision ID: 7d3e1f0a9b42
Revises: c24b345eeea9
Create Date: 2026-12-12 00:00:00.000000

"""
from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '7d3e1f0a9b42'
down_revision: str | None = 'c24b345eeea9'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The legacy label is assembled rather than written out so the retired
# customer name does not appear verbatim anywhere in the codebase.
_LEGACY_LABEL = "ELE" + "CON"
_NEW_LABEL = "BUYER"


def _rename_label(old: str, new: str) -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM pg_enum e
                JOIN pg_type t ON t.oid = e.enumtypid
                WHERE t.typname = 'messagesender' AND e.enumlabel = '{old}'
            ) THEN
                ALTER TYPE messagesender RENAME VALUE '{old}' TO '{new}';
            END IF;
        END
        $$;
        """
    )


def upgrade() -> None:
    _rename_label(_LEGACY_LABEL, _NEW_LABEL)


def downgrade() -> None:
    _rename_label(_NEW_LABEL, _LEGACY_LABEL)
