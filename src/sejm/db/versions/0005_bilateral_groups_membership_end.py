"""add membershipEnd to members of raw.bilateral_groups

The API gives membershipEnd for members who left a bilateral group; for most members it is
absent (still in the group). The ingestion schema now carries the field, so rows loaded from
now on always have the key, null when the API leaves it out.

members is jsonb (one member object per row), so there is no DDL here: existing rows get
"membershipEnd": null added so that all rows share the same shape. Rows loaded before this
revision never had the field, so null is the correct backfill until they are reloaded.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-21

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE raw.bilateral_groups
        SET members = members || '{"membershipEnd": null}'::jsonb
        WHERE jsonb_typeof(members) = 'object'
          AND NOT (members ? 'membershipEnd')
        """
    )
    op.execute(
        "COMMENT ON COLUMN raw.bilateral_groups.members IS "
        "'one member object: club, id, membershipEnd (null while still a member), "
        "membershipStart, name, senator, type'"
    )


def downgrade() -> None:
    op.execute("COMMENT ON COLUMN raw.bilateral_groups.members IS NULL")
    op.execute(
        """
        UPDATE raw.bilateral_groups
        SET members = members - 'membershipEnd'
        WHERE jsonb_typeof(members) = 'object'
          AND members ? 'membershipEnd'
        """
    )
