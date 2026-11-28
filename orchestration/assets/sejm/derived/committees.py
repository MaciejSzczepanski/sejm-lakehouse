import dagster as dg
import polars as pl
import sqlalchemy as sa

from orchestration.assets.sejm.partitions import term_partition
from orchestration.resources import PostgresResource
from sejm.derived.committee_transcripts import build_tables


def _load_published_html(engine: sa.engine.Engine, term: int) -> pl.DataFrame:
    """Published records only - rows still waiting for the API (404) have no HTML."""
    query = sa.text("""
SELECT committee_sitting_key, term, code, num, html
FROM raw.committee_sitting_html
WHERE term = :term AND http_status = 200
""")
    with engine.connect() as conn:
        return pl.read_database(
            query,
            connection=conn,
            execute_options={"parameters": {"term": term}},
        )


def _counts(df: pl.DataFrame, column: str) -> dict[str, int]:
    return {
        str(value): count
        for value, count in df[column].value_counts(sort=True).iter_rows()
    }


@dg.multi_asset(
    outs={
        "committee_sitting_transcripts": dg.AssetOut(
            key_prefix="derived",
            io_manager_key="postgres_io_manager",
            description="Header text, committees and listed speakers of every "
            "published committee sitting record, one row per committee sitting.",
        ),
        "committee_utterances": dg.AssetOut(
            key_prefix="derived",
            io_manager_key="postgres_io_manager",
            description="Speaker turns of committee sitting records with the "
            "speaker's type, club and government function, one row per turn of "
            "each distinct record (joint sittings counted once).",
        ),
    },
    group_name="sejm",
    partitions_def=term_partition,
    # The records are queried below; loading the raw partition through the IO manager would
    # also pull the fetch-state rows without HTML.
    deps=[dg.AssetKey(["raw", "committee_sitting_html"])],
)
def committee_transcripts(
    context: dg.AssetExecutionContext, postgres: PostgresResource
) -> tuple[pl.DataFrame | None, pl.DataFrame | None]:
    """Committee sitting HTML -> header text and speaker utterances. The whole term is
    reparsed on every run; the IO manager replaces the partition."""
    term = int(context.partition_key)
    raw = _load_published_html(postgres.get_engine(), term)
    if raw.is_empty():
        context.log.info(f"no published committee sitting records for term {term}")
        return None, None

    transcripts, utterances = build_tables(raw)
    without_turns = transcripts.filter(pl.col("utterances_count") == 0)
    context.log.info(
        f"{transcripts.height} committee sittings, "
        f"{transcripts['transcript_key'].n_unique()} distinct records, "
        f"{utterances.height} utterances, {without_turns.height} records without "
        f"speaker turns: {without_turns.select('code', 'num').rows()}"
    )

    context.add_output_metadata(
        {
            "distinct_records": transcripts["transcript_key"].n_unique(),
            "records_without_turns": without_turns.height,
        },
        output_name="committee_sitting_transcripts",
    )
    context.add_output_metadata(
        {
            "speaker_type": _counts(utterances, "speaker_type"),
            "government_function": _counts(
                utterances.filter(pl.col("government_function").is_not_null()),
                "government_function",
            ),
        },
        output_name="committee_utterances",
    )
    return transcripts, utterances
