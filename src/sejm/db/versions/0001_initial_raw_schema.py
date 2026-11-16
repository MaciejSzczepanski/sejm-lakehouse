"""create the initial raw schema and tables

The tables mirror the schemas produced by the ingestion assets. Nested API
fields are stored as JSONB, and bookkeeping columns are added for the
orchestration layer.

Revision ID: 0001
Revises:
Create Date: 2026-08-15

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE SCHEMA IF NOT EXISTS raw")

    op.create_table(
        "deputies",
        sa.Column("deputy_key", sa.CHAR(64)),
        sa.Column("accusative_name", sa.Text()),
        sa.Column("active", sa.Boolean()),
        sa.Column("birth_date", sa.Text()),
        sa.Column("birth_location", sa.Text()),
        sa.Column("club", sa.Text()),
        sa.Column("district_name", sa.Text()),
        sa.Column("district_num", sa.BigInteger()),
        sa.Column("education_level", sa.Text()),
        sa.Column("email", sa.Text()),
        sa.Column("first_last_name", sa.Text()),
        sa.Column("first_name", sa.Text()),
        sa.Column("genitive_name", sa.Text()),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("last_first_name", sa.Text()),
        sa.Column("last_name", sa.Text()),
        sa.Column("number_of_votes", sa.BigInteger()),
        sa.Column("profession", sa.Text()),
        sa.Column("second_name", sa.Text()),
        sa.Column("voivodeship", sa.Text()),
        sa.Column("inactive_cause", sa.Text()),
        sa.Column("waiver_desc", sa.Text()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_deputies_partition_key",
        "deputies",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_deputies_id_term", "deputies", ["id", "term"], schema="raw"
    )

    op.create_table(
        "sittings",
        sa.Column(
            "sitting_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("dates", postgresql.JSONB()),
        sa.Column("number", sa.BigInteger()),
        sa.Column("current", sa.Boolean()),
        sa.Column("title", sa.Text()),
        sa.Column("term", sa.Integer()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_sittings_partition_key",
        "sittings",
        ["_dagster_partition_key"],
        schema="raw",
    )

    op.create_table(
        "sitting_days",
        sa.Column(
            "sitting_day_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("dates", sa.Date()),
        sa.Column("number", sa.BigInteger()),
        sa.Column("current", sa.Boolean()),
        sa.Column("term", sa.Integer()),
        sa.Column("partition_key", sa.Text(), nullable=False),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_sitting_days_partition_key",
        "sitting_days",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_sitting_days_sitting_key",
        "sitting_days",
        ["partition_key"],
        schema="raw",
    )

    op.create_table(
        "statements",
        sa.Column(
            "statement_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("date", sa.Date()),
        sa.Column("proceeding_num", sa.Integer()),
        sa.Column("end_date_time", sa.DateTime(timezone=False)),
        sa.Column("function", sa.Text()),
        sa.Column("member_i_d", sa.BigInteger()),
        sa.Column("name", sa.Text()),
        sa.Column("num", sa.BigInteger()),
        sa.Column("rapporteur", sa.Boolean()),
        sa.Column("secretary", sa.Boolean()),
        sa.Column("start_date_time", sa.DateTime(timezone=False)),
        sa.Column("unspoken", sa.Boolean()),
        sa.Column("term", sa.Integer()),
        sa.Column("link", sa.Text()),
        sa.Column("text_raw", sa.Text()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sitting", sa.BigInteger()),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_statements_partition_key",
        "statements",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_statements_term_sitting_num",
        "statements",
        ["term", "sitting", "num"],
        schema="raw",
    )

    op.create_table(
        "voting_day",
        sa.Column(
            "voting_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("abstain", sa.BigInteger()),
        sa.Column("against_all", sa.BigInteger()),
        sa.Column("date", sa.DateTime(timezone=False)),
        sa.Column("description", sa.Text()),
        sa.Column("kind", sa.Text()),
        sa.Column("links", postgresql.JSONB()),
        sa.Column("majority_type", sa.Text()),
        sa.Column("majority_votes", sa.BigInteger()),
        sa.Column("no", sa.BigInteger()),
        sa.Column("not_participating", sa.BigInteger()),
        sa.Column("present", sa.BigInteger()),
        sa.Column("sitting", sa.BigInteger()),
        sa.Column("sitting_day", sa.BigInteger()),
        sa.Column("term", sa.BigInteger()),
        sa.Column("title", sa.Text()),
        sa.Column("topic", sa.Text()),
        sa.Column("total_voted", sa.BigInteger()),
        sa.Column("votes", postgresql.JSONB()),
        sa.Column("voting_number", sa.BigInteger()),
        sa.Column("voting_options", postgresql.JSONB()),
        sa.Column("yes", sa.BigInteger()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_voting_day_partition_key",
        "voting_day",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_voting_day_term_sitting_num",
        "voting_day",
        ["term", "sitting", "voting_number"],
        schema="raw",
    )

    for table_name, raw_id_column in (
        ("interpellations", "interpellation_key"),
        ("written_questions", "written_question_key"),
    ):
        op.create_table(
            table_name,
            sa.Column(
                raw_id_column,
                sa.CHAR(64),
                primary_key=True,
            ),
            sa.Column("num", sa.BigInteger()),
            sa.Column("term", sa.BigInteger()),
            sa.Column("title", sa.Text()),
            sa.Column("receipt_date", sa.Date()),
            sa.Column("sent_date", sa.Date()),
            sa.Column("last_modified", sa.DateTime(timezone=False)),
            sa.Column("answer_delayed_days", sa.BigInteger()),
            sa.Column("from", postgresql.JSONB()),
            sa.Column("to", postgresql.JSONB()),
            sa.Column("links", postgresql.JSONB()),
            sa.Column("recipient_details", postgresql.JSONB()),
            sa.Column("replies", postgresql.JSONB()),
            sa.Column("text_raw", sa.Text()),
            sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("_dagster_partition_key", sa.Text()),
            schema="raw",
        )
        op.create_index(
            f"ix_raw_{table_name}_partition_key",
            table_name,
            ["_dagster_partition_key"],
            schema="raw",
        )
        op.create_index(
            f"ix_raw_{table_name}_term_num",
            table_name,
            ["term", "num"],
            schema="raw",
        )

    op.create_table(
        "bilateral_groups",
        sa.Column(
            "bilateral_group_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("id", sa.BigInteger(), nullable=False),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text()),
        sa.Column("eng_name", sa.Text()),
        sa.Column("appointment_date", sa.Date()),
        sa.Column("members", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_bilateral_groups_partition_key",
        "bilateral_groups",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_bilateral_groups_id_term",
        "bilateral_groups",
        ["id", "term"],
        schema="raw",
    )

    op.create_table(
        "clubs",
        sa.Column(
            "club_key",
            sa.CHAR(64),
            primary_key=True,
        ),
        sa.Column("name_short", sa.Text(), nullable=False),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text()),
        sa.Column("members_count", sa.BigInteger()),
        sa.Column("members", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_clubs_partition_key",
        "clubs",
        ["_dagster_partition_key"],
        schema="raw",
    )

    op.create_table(
        "committees",
        sa.Column(
            "committee_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("name", sa.Text()),
        sa.Column("name_genitive", sa.Text()),
        sa.Column("type", sa.Text()),
        sa.Column("scope", sa.Text()),
        sa.Column("phone", sa.Text()),
        sa.Column("appointment_date", sa.Date()),
        sa.Column("composition_date", sa.Date()),
        sa.Column("members", postgresql.JSONB()),
        sa.Column("sub_committees", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_committees_partition_key",
        "committees",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_committees_code_term",
        "committees",
        ["code", "term"],
        schema="raw",
    )

    op.create_table(
        "prints",
        sa.Column(
            "print_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Text(), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("change_date", sa.DateTime(timezone=False)),
        sa.Column("delivery_date", sa.Date()),
        sa.Column("document_date", sa.Date()),
        sa.Column("attachments", postgresql.JSONB()),
        sa.Column("process_print", postgresql.JSONB()),
        sa.Column("additional_prints", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_prints_partition_key",
        "prints",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_prints_term_number",
        "prints",
        ["term", "number"],
        schema="raw",
    )

    op.create_table(
        "committees_sittings",
        sa.Column(
            "committee_sitting_key",
            sa.CHAR(64),
            primary_key=True,
        ),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("num", sa.BigInteger(), nullable=False),
        sa.Column("date", sa.Date()),
        sa.Column("start_date_time", sa.DateTime(timezone=False)),
        sa.Column("end_date_time", sa.DateTime(timezone=False)),
        sa.Column("agenda", sa.Text()),
        sa.Column("closed", sa.Boolean()),
        sa.Column("remote", sa.Boolean()),
        sa.Column("room", sa.Text()),
        sa.Column("city", sa.Text()),
        sa.Column("status", sa.Text()),
        sa.Column("comments", sa.Text()),
        sa.Column("notes", sa.Text()),
        sa.Column("joint_with", postgresql.JSONB()),
        sa.Column("video", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_committees_sittings_partition_key",
        "committees_sittings",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_committees_sittings_term_code_num",
        "committees_sittings",
        ["term", "code", "num"],
        schema="raw",
    )

    op.create_table(
        "committee_sitting_html",
        sa.Column("committee_sitting_key", sa.CHAR(64), primary_key=True),
        sa.Column("html", sa.Text()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    # op.create_foreign_key()
    op.create_index(
        "ix_raw_committee_sitting_html_partition_key",
        "committee_sitting_html",
        ["_dagster_partition_key"],
        schema="raw",
    )

    op.create_table(
        "process_details",
        sa.Column(
            "process_detail_raw_id",
            sa.BigInteger(),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("term", sa.BigInteger(), nullable=False),
        sa.Column("number", sa.Text(), nullable=False),
        sa.Column("title", sa.Text()),
        sa.Column("title_final", sa.Text()),
        sa.Column("description", sa.Text()),
        sa.Column("comments", sa.Text()),
        sa.Column("document_type", sa.Text()),
        sa.Column("document_type_enum", sa.Text()),
        sa.Column("urgency_status", sa.Text()),
        sa.Column("ue", sa.Text()),
        sa.Column("eli", sa.Text()),
        sa.Column("address", sa.Text()),
        sa.Column("display_address", sa.Text()),
        sa.Column("rcl_link", sa.Text()),
        sa.Column("rcl_num", sa.Text()),
        sa.Column("legislative_committee", sa.Boolean()),
        sa.Column("passed", sa.Boolean()),
        sa.Column("principle_of_subsidiarity", sa.Boolean()),
        sa.Column("shorten_procedure", sa.Boolean()),
        sa.Column("change_date", sa.DateTime(timezone=False)),
        sa.Column("closure_date", sa.Date()),
        sa.Column("document_date", sa.Date()),
        sa.Column("process_start_date", sa.Date()),
        sa.Column("web_generated_date", sa.DateTime(timezone=False)),
        sa.Column("links", postgresql.JSONB()),
        sa.Column("stages", postgresql.JSONB()),
        sa.Column("prints_considered_jointly", postgresql.JSONB()),
        sa.Column("_loaded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("_dagster_partition_key", sa.Text()),
        schema="raw",
    )
    op.create_index(
        "ix_raw_process_details_partition_key",
        "process_details",
        ["_dagster_partition_key"],
        schema="raw",
    )
    op.create_index(
        "ix_raw_process_details_term_number",
        "process_details",
        ["term", "number"],
        schema="raw",
    )


def downgrade() -> None:
    op.drop_table("process_details", schema="raw")
    op.drop_table("committee_sitting_html", schema="raw")
    op.drop_table("committees_sittings", schema="raw")
    op.drop_table("prints", schema="raw")
    op.drop_table("committees", schema="raw")
    op.drop_table("clubs", schema="raw")
    op.drop_table("bilateral_groups", schema="raw")
    op.drop_table("written_questions", schema="raw")
    op.drop_table("interpellations", schema="raw")
    op.drop_table("voting_day", schema="raw")
    op.drop_table("statements", schema="raw")
    op.drop_table("sitting_days", schema="raw")
    op.drop_table("sittings", schema="raw")
    op.drop_table("deputies", schema="raw")
    op.execute("DROP SCHEMA IF EXISTS raw CASCADE")
