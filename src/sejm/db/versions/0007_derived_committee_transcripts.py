"""create derived.committee_sitting_transcripts and derived.committee_utterances

Committee sitting records (raw.committee_sitting_html) parsed into a header and speaker
turns by sejm.derived.committee_transcripts.

A joint sitting of several committees has one record, returned identically for each of them,
so utterances hang off transcript_key (sha256 of the HTML) and are stored once per record;
committee_sitting_transcripts maps every committee sitting to its record.

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-27

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRANSCRIPT_KEY_COMMENT = (
    "sha256 of the record HTML; shared by the committee sittings of a joint sitting"
)


def upgrade() -> None:
    op.create_table(
        "committee_sitting_transcripts",
        sa.Column("committee_sitting_key", sa.CHAR(64), primary_key=True),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("num", sa.BigInteger(), nullable=False),
        sa.Column(
            "transcript_key",
            sa.CHAR(64),
            nullable=False,
            comment=_TRANSCRIPT_KEY_COMMENT,
        ),
        sa.Column(
            "committees",
            postgresql.JSONB(),
            comment="committees of the record: [{name, sitting_num}]",
        ),
        sa.Column(
            "listed_speakers",
            postgresql.JSONB(),
            comment="speaker list at the top of the record, labels as published",
        ),
        sa.Column(
            "header_text",
            sa.Text(),
            comment="text before the first speaker: chair, agenda, attendees",
        ),
        sa.Column("utterances_count", sa.Integer(), nullable=False),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="derived",
    )
    op.create_index(
        "ix_derived_committee_sitting_transcripts_partition_key",
        "committee_sitting_transcripts",
        ["_dagster_partition_key"],
        schema="derived",
    )
    op.create_index(
        "ix_derived_committee_sitting_transcripts_transcript_key",
        "committee_sitting_transcripts",
        ["transcript_key"],
        schema="derived",
    )

    op.create_table(
        "committee_utterances",
        sa.Column(
            "utterance_key",
            sa.CHAR(64),
            primary_key=True,
            comment="sha256 of transcript_key|seq",
        ),
        sa.Column(
            "transcript_key",
            sa.CHAR(64),
            nullable=False,
            comment=_TRANSCRIPT_KEY_COMMENT,
        ),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column(
            "seq",
            sa.Integer(),
            nullable=False,
            comment="order of the turn in the record, from 1",
        ),
        sa.Column(
            "speaker_label",
            sa.Text(),
            nullable=False,
            comment="label as published, without the colon",
        ),
        sa.Column(
            "speaker_type",
            sa.Text(),
            nullable=False,
            comment="deputy, government, sejm_presidium, witness, legislator, senator, "
            "unidentified or other",
        ),
        sa.Column(
            "is_presiding",
            sa.Boolean(),
            nullable=False,
            comment="Przewodniczący/Przewodnicząca poseł - chairs the sitting",
        ),
        sa.Column(
            "deputy_name",
            sa.Text(),
            comment="name from a deputy or Sejm presidium label",
        ),
        sa.Column(
            "club",
            sa.Text(),
            comment="club from the label, as published (not normalized)",
        ),
        sa.Column(
            "outside_committee",
            sa.Boolean(),
            nullable=False,
            comment="label says 'spoza składu' (Komisji/podkomisji)",
        ),
        sa.Column(
            "government_function",
            sa.Text(),
            comment="title of a government speaker: premier, wicepremier, minister, "
            "sekretarz stanu, podsekretarz stanu, pełnomocnik rządu, or for ministry/KPRM "
            "civil servants dyrektor, zastępca dyrektora, naczelnik, pracownik "
            "ministerstwa; NULL outside the government",
        ),
        sa.Column("text", sa.Text(), comment="paragraphs joined with newlines"),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="derived",
    )
    op.create_index(
        "ix_derived_committee_utterances_partition_key",
        "committee_utterances",
        ["_dagster_partition_key"],
        schema="derived",
    )
    op.create_index(
        "ix_derived_committee_utterances_transcript_key",
        "committee_utterances",
        ["transcript_key", "seq"],
        unique=True,
        schema="derived",
    )


def downgrade() -> None:
    op.drop_table("committee_utterances", schema="derived")
    op.drop_table("committee_sitting_transcripts", schema="derived")
