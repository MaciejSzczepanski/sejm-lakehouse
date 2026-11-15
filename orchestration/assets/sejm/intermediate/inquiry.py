import dagster as dg
import polars as pl
import sqlalchemy as sa

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import PostgresResource
from sejm.intermediate.inquiry_duplicates import (
    DEFAULT_MAX_EDIT_WORDS,
    DEFAULT_SIMILARITY_THRESHOLD,
    GROUP_KEYS,
    InquiryDocKind,
    find_inquiry_duplicates,
)

# kind -> (raw table, its key column)
_RAW_SOURCES: dict[InquiryDocKind, tuple[str, str]] = {
    "interpellation": ("interpellations", "interpellation_key"),
    "written_question": ("written_questions", "written_question_key"),
}


class InquiryDuplicatesConfig(dg.Config):
    # Cosine pre-filter: only pairs at or above it are diffed word by word.
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD
    # A copy differs from its original by at most this many words (distinct edits).
    max_edit_words: int = DEFAULT_MAX_EDIT_WORDS


def _load_raw(
    engine: sa.engine.Engine, kind: InquiryDocKind, term: int
) -> pl.DataFrame:
    """Only the columns the comparison needs. Going through the IO manager's load_input would
    `select *`, pulling the replies/links/recipient_details JSONB for every row as well."""
    table, key_column = _RAW_SOURCES[kind]
    query = sa.text(f"""
SELECT {key_column} AS inquiry_key, num, term, title, receipt_date, "from", text_raw
FROM raw.{table}
WHERE term = :term
""")
    with engine.connect() as conn:
        return pl.read_database(
            query,
            connection=conn,
            execute_options={"parameters": {"term": term}},
            schema_overrides={"from": pl.List(pl.String)},
        )


@dg.asset(
    key_prefix="intermediate",
    group_name="sejm",
    partitions_def=term_partition,
    io_manager_key="postgres_io_manager",
    deps=[
        dg.AssetKey(["raw", "interpellations"]),
        dg.AssetKey(["raw", "written_questions"]),
    ],
)
def inquiry_duplicates(
    context: dg.AssetExecutionContext,
    config: InquiryDuplicatesConfig,
    postgres: PostgresResource,
) -> pl.DataFrame | None:
    """Near-duplicate flags per (inquiry, author): same deputy, same receipt date, title + body
    differing from the original by at most `max_edit_words` words. Interpellations and written
    questions are compared separately."""
    term = int(context.partition_key)
    engine = postgres.get_engine()

    # One kind at a time, so only one corpus of parsed texts is held in memory.
    results: list[pl.DataFrame] = []
    for kind in _RAW_SOURCES:
        raw = _load_raw(engine, kind, term)
        if raw.is_empty():
            context.log.info(f"{kind}: no rows for term {term}, skipping")
            continue
        flagged = find_inquiry_duplicates(
            raw,
            kind,
            similarity_threshold=config.similarity_threshold,
            max_edit_words=config.max_edit_words,
        )
        compared_groups = (
            flagged.filter(pl.col("max_similarity").is_not_null())
            .group_by(GROUP_KEYS)
            .len()
        )
        context.log.info(
            f"{kind}: {raw.height} inquiries, {flagged.height} (inquiry, author) rows, "
            f"{compared_groups.height} groups compared, largest group "
            f"{compared_groups['len'].max() if compared_groups.height else 0}, "
            f"{flagged['is_duplicate'].sum()} duplicates"
        )
        results.append(flagged)

    if not results:
        return None
    result = pl.concat(results)
    context.add_output_metadata(
        {
            "similarity_threshold": config.similarity_threshold,
            "max_edit_words": config.max_edit_words,
            "duplicate_share": int(result["is_duplicate"].sum())
            / result.height,
        }
    )
    return result
