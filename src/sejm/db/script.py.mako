<%!
    # ruff format wants double-quoted string literals; repr() defaults to
    # single quotes. Revision ids are alphanumeric, so a plain swap is safe.
    def pyquote(value):
        return repr(value).replace("'", '"')
%>\
"""${message}

Revision ID: ${up_revision}
Revises: ${down_revision | comma,n}
Create Date: ${create_date}

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
${imports if imports else ""}
# revision identifiers, used by Alembic.
revision: str = ${pyquote(up_revision)}
down_revision: str | None = ${pyquote(down_revision)}
branch_labels: str | Sequence[str] | None = ${pyquote(branch_labels)}
depends_on: str | Sequence[str] | None = ${pyquote(depends_on)}


def upgrade() -> None:
    ${upgrades if upgrades else "pass"}


def downgrade() -> None:
    ${downgrades if downgrades else "pass"}
