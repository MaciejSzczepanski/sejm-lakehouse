"""create the intermediate schema and inquiry_duplicates table

One row per (inquiry, author) - interpellations and written questions - flagging
near-identical documents a deputy filed on the same receipt date.

Revision ID: 0002
Revises: 0001
Create Date: 2026-11-14

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS intermediate")

    op.create_table(
        "inquiry_duplicates",
        sa.Column("inquiry_author_key", sa.CHAR(64), primary_key=True),
        sa.Column("inquiry_key", sa.CHAR(64), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("num", sa.BigInteger(), nullable=False),
        sa.Column("deputy_id", sa.BigInteger(), nullable=False),
        sa.Column("receipt_date", sa.Date()),
        sa.Column("title", sa.Text()),
        sa.Column("authors_count", sa.Integer()),
        sa.Column("has_text", sa.Boolean(), nullable=False),
        sa.Column("cluster_size", sa.Integer(), nullable=False),
        sa.Column("original_num", sa.BigInteger(), nullable=False),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False),
        # words changed relative to original_num (distinct edits); NULL for originals
        sa.Column("edit_words", sa.Integer()),
        sa.Column("max_similarity", sa.Double()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="intermediate",
    )
    op.create_index(
        "ix_intermediate_inquiry_duplicates_partition_key",
        "inquiry_duplicates",
        ["_dagster_partition_key"],
        schema="intermediate",
    )
    op.create_index(
        "ix_intermediate_inquiry_duplicates_term_deputy",
        "inquiry_duplicates",
        ["term", "deputy_id"],
        schema="intermediate",
    )


def downgrade() -> None:
    op.drop_table("inquiry_duplicates", schema="intermediate")
    op.execute("DROP SCHEMA IF EXISTS intermediate CASCADE")
