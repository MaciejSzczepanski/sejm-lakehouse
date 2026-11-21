"""track fetch attempts in raw.committee_sitting_html

The HTML record of a committee sitting is published days or weeks after the sitting; until
then the API answers 404. Every committee sitting gets one row here holding the outcome of the
latest attempt (html stays NULL while the status is 404), so the sittings still waiting for
their HTML are a query over this table and raw.committees_sittings, not a separate queue.

term, code and num are stored as columns instead of being parsed out of the key, which is
the sha256 of "code|num|term" as in raw.committees_sittings.

The table was empty when this ran, so the new columns are NOT NULL without defaults.

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-21

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TABLE = "committee_sitting_html"
_UNIQUE = "uq_raw_committee_sitting_html_term_code_num"


def upgrade() -> None:
    columns = [
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("num", sa.BigInteger(), nullable=False),
        sa.Column(
            "http_status",
            sa.SmallInteger(),
            nullable=False,
            comment="status of the latest attempt: 200, or 404 while not published yet",
        ),
        sa.Column(
            "attempts",
            sa.Integer(),
            nullable=False,
            comment="number of fetch attempts so far",
        ),
        sa.Column("first_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=False),
    ]
    for column in columns:
        op.add_column(_TABLE, column, schema="raw")

    op.create_unique_constraint(_UNIQUE, _TABLE, ["term", "code", "num"], schema="raw")
    op.execute(
        "COMMENT ON COLUMN raw.committee_sitting_html.html IS "
        "'NULL until the API publishes the record (http_status 404)'"
    )


def downgrade() -> None:
    op.execute("COMMENT ON COLUMN raw.committee_sitting_html.html IS NULL")
    op.drop_constraint(_UNIQUE, _TABLE, schema="raw", type_="unique")
    for column in (
        "last_attempt_at",
        "first_attempt_at",
        "attempts",
        "http_status",
        "num",
        "code",
        "term",
    ):
        op.drop_column(_TABLE, column, schema="raw")
