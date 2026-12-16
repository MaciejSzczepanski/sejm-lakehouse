import dagster as dg
import polars as pl

from orchestration.assets.sejm.derived.committees import counts_metadata
from orchestration.assets.sejm.partitions import sitting_day_partition
from sejm.derived.statement_transcripts import build_tables


@dg.multi_asset(
    outs={
        "statement_transcripts": dg.AssetOut(
            kinds={"python", "polars"},
            key_prefix="derived",
            io_manager_key="lake_io_manager",
            description="Agenda item, speaker heading and header text of every "
            "statement of a sitting day, one row per statement.",
        ),
        "statement_utterances": dg.AssetOut(
            kinds={"python", "polars"},
            key_prefix="derived",
            io_manager_key="lake_io_manager",
            description="Speaker turns of sitting statements - the statement "
            "speaker's own and those woven in (presiding marshal, others) - with the "
            "speaker's type, name and government function, one row per turn.",
        ),
        "statement_interjections": dg.AssetOut(
            kinds={"python", "polars"},
            key_prefix="derived",
            io_manager_key="lake_io_manager",
            description="Transcriber's notes taken out of the turns - heckling, "
            "reactions of the room (applause, the bell, ...) and procedural notes - "
            "one row per note.",
        ),
    },
    ins={"statements": dg.AssetIn(key=dg.AssetKey(["raw", "statements"]))},
    group_name="statements",
    partitions_def=sitting_day_partition,
)
def parse_statements(
    context: dg.AssetExecutionContext, statements: pl.DataFrame
) -> tuple[pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    """Statement HTML of a sitting day -> agenda item, speaker utterances and interjections.
    The IO manager replaces the partition, so a day without statements clears its rows."""
    transcripts, utterances, interjections = build_tables(statements)
    context.log.info(
        f"{transcripts.height} statements, {utterances.height} utterances, "
        f"{utterances.filter(~pl.col('is_statement_speaker')).height} woven-in turns, "
        f"{interjections.height} interjections"
    )
    context.add_output_metadata(
        {
            "speaker_type": counts_metadata(utterances, "speaker_type"),
            "government_function": counts_metadata(
                utterances.filter(pl.col("government_function").is_not_null()),
                "government_function",
            ),
        },
        output_name="statement_utterances",
    )
    context.add_output_metadata(
        {
            "kind": counts_metadata(interjections, "kind"),
            "event_types": counts_metadata(
                interjections.explode("event_types", keep_nulls=False), "event_types"
            ),
        },
        output_name="statement_interjections",
    )
    return transcripts, utterances, interjections
