from datetime import datetime
from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.keys import parse_sitting_day_key
from utils.polars_schema import align_to_schema

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

schema_statements = pl.Schema(
    [
        ("date", pl.Date),
        ("proceedingNum", pl.Int32),
        ("endDateTime", pl.Datetime(time_zone=None)),
        ("function", pl.String),
        ("memberID", pl.Int64),
        ("name", pl.String),
        ("num", pl.Int64),
        ("rapporteur", pl.Boolean),
        ("secretary", pl.Boolean),
        ("startDateTime", pl.Datetime(time_zone=None)),
        ("unspoken", pl.Boolean),
        ("term", pl.Int32),
        ("link", pl.String),
        ("statement", pl.String),
        ("_loaded_at", pl.Datetime(time_unit="us", time_zone=None)),
        ("sitting", pl.Int64),
    ]
)


def fetch_statements_for_day(
    client: SejmApiClient, sitting_day_key: str
) -> pl.DataFrame:
    """Statements in given sitting day. sitting_day_key format: 'term_sittingNr_date'."""
    term, sitting_nr, sitting_date = parse_sitting_day_key(sitting_day_key)

    response = client.fetch_data(
        f"term{term}/proceedings/{sitting_nr}/{sitting_date}/transcripts"
    )
    statements_day_list = pl.DataFrame(response.json())
    if statements_day_list.shape[0] == 0:
        return align_to_schema(statements_day_list, schema_statements)
    statements_day_meta = (
        statements_day_list.with_columns(term=pl.lit(term))
        .unnest("statements")
        .filter(pl.col("date").str.to_datetime().dt.date() == sitting_date)
        .with_columns(
            link=pl.concat_str(
                pl.lit("term"),
                pl.col("term"),
                pl.lit("/"),
                pl.lit("proceedings/"),
                pl.col("proceedingNum"),
                pl.lit("/"),
                pl.col("date"),
                pl.lit("/"),
                pl.lit("transcripts/"),
                pl.col("num"),
            )
        )
    )
    statements_text = []
    for row in statements_day_meta.iter_rows(named=True):
        response = client.fetch_data(row["link"])
        statement_text = response.text
        statements_text.append({"num": row["num"], "statement": statement_text})
    statements_text = pl.DataFrame(statements_text)
    statements_with_meta_df = statements_day_meta.join(
        statements_text, on="num", how="left"
    ).with_columns(_loaded_at=pl.lit(datetime.now(tz=WARSAW_TZ)))
    # add notification on schema change
    return align_to_schema(statements_with_meta_df, schema_statements)
