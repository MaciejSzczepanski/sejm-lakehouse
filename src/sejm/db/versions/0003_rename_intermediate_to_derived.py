"""rename the intermediate schema to derived

The schema holds tables computed in Python by the Dagster assets. "intermediate" is the name
of a dbt layer (int_ models between staging and marts), so the Python layer gets a name that
doesn't collide with it. Tables and data are kept; only the schema and index names change.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-21

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES = [
    "inquiry_duplicates_partition_key",
    "inquiry_duplicates_term_deputy",
]


def upgrade() -> None:
    op.execute("ALTER SCHEMA intermediate RENAME TO derived")
    for index in _INDEXES:
        op.execute(
            f"ALTER INDEX derived.ix_intermediate_{index} RENAME TO ix_derived_{index}"
        )


def downgrade() -> None:
    for index in _INDEXES:
        op.execute(
            f"ALTER INDEX derived.ix_derived_{index} RENAME TO ix_intermediate_{index}"
        )
    op.execute("ALTER SCHEMA derived RENAME TO intermediate")
