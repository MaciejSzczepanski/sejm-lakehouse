from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.keys import parse_sitting_day_key
from utils.polars_schema import from_json, to_snake

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

schema_transcripts_day = pl.Schema(
    {
        "date": pl.Date,
        "proceedingNum": pl.Int32,
        "statements": pl.List(
            pl.Struct(
                {
                    "endDateTime": pl.Datetime(time_zone=None),
                    "function": pl.String,
                    "memberID": pl.Int64,
                    "name": pl.String,
                    "num": pl.Int64,
                    "rapporteur": pl.Boolean,
                    "secretary": pl.Boolean,
                    "startDateTime": pl.Datetime(time_zone=None),
                    "unspoken": pl.Boolean,
                }
            )
        ),
    }
)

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


def list_statements(client: SejmApiClient, sitting_day_key: str) -> pl.DataFrame:
    """The statements the API has for the sitting day, without their texts. No rows until the
    transcript is published: the API answers 200 with an empty list, for a day without a
    sitting too. sitting_day_key format: 'term_sittingNr_date'."""
    term, sitting_nr, sitting_date = parse_sitting_day_key(sitting_day_key)
    response = client.fetch_data(
        f"term{term}/proceedings/{sitting_nr}/{sitting_date}/transcripts"
    )
    return (
        from_json(response.json(), schema_transcripts_day)
        .explode("statements", empty_as_null=False, keep_nulls=False)
        .unnest("statements")
        .rename(to_snake)
        .filter(pl.col("date") == sitting_date)
    )


def fetch_statements_for_day(
    client: SejmApiClient, sitting_day_key: str
) -> pl.DataFrame:
    """Statements in given sitting day. sitting_day_key format: 'term_sittingNr_date'."""
    term, _, _ = parse_sitting_day_key(sitting_day_key)
    statements_day = list_statements(client, sitting_day_key)
    if statements_day.is_empty():
        return from_json([], schema_statements)
    statements_day_meta = statements_day.with_columns(
        term=pl.lit(term, dtype=pl.Int32)
    ).with_columns(
        link=pl.concat_str(
            pl.lit("term"),
            pl.col("term"),
            pl.lit("/"),
            pl.lit("proceedings/"),
            pl.col("proceeding_num"),
            pl.lit("/"),
            pl.col("date"),
            pl.lit("/"),
            pl.lit("transcripts/"),
            pl.col("num"),
        )
    )
    statements_text = []
    for row in statements_day_meta.iter_rows(named=True):
        response = client.fetch_data(row["link"])
        statement_text = response.text
        statements_text.append({"num": row["num"], "statement": statement_text})
    statements_text = pl.DataFrame(
        statements_text, schema={"num": pl.Int64, "statement": pl.String}
    )
    return (
        statements_day_meta.join(statements_text, on="num", how="left")
        .with_columns(
            _loaded_at=pl.lit(None, dtype=pl.Datetime(time_unit="us")),
            sitting=pl.lit(None, dtype=pl.Int64),
        )
        .select(to_snake(name) for name in schema_statements)
    )
