"""create raw.clubs_members

Members of each club across the whole term, from clubs/{club}/members - unlike
raw.clubs.members, which only lists the club's current executive committee. Members
who left the club are kept, with leave_date set.

The asset explodes the functions list, so a member has one row per function they held
in the club (functions is one function object per row, NULL when they held none). There
is no natural key, hence the surrogate primary key.

Dates stay text, as the ingestion schema reads them from the API.

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-24

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "clubs_members",
        sa.Column(
            "club_member_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "club_id",
            sa.Text(),
            nullable=False,
            comment="club short name, raw.clubs.name_short",
        ),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("id", sa.BigInteger(), nullable=False, comment="deputy id"),
        sa.Column("first_name", sa.Text()),
        sa.Column("last_name", sa.Text()),
        sa.Column("function", sa.Text(), comment="current function in the club"),
        sa.Column(
            "functions",
            postgresql.JSONB(),
            comment="one function object: appointmentDate, dismissalDate, "
            "functionType, name",
        ),
        sa.Column("join_date", sa.Text()),
        sa.Column("leave_date", sa.Text(), comment="NULL while still a member"),
        sa.Column("mandate_expired", sa.Text()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_clubs_members_partition_key",
        "clubs_members",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_clubs_members_club_id_term",
        "clubs_members",
        ["club_id", "term"],
        schema="raw",
    )


def downgrade() -> None:
    op.drop_table("clubs_members", schema="raw")
