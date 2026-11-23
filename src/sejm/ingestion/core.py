import logging
from datetime import datetime

import polars as pl

from sejm.ingestion.client import SejmApiClient
from sejm.ingestion.config import CURRENT_TERM, WARSAW_TZ
from utils.hashing import to_sha256
from utils.polars_schema import from_json

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

deputies_schema = pl.Schema(
    [
        ("deputy_key", pl.String),
        ("accusativeName", pl.String),
        ("active", pl.Boolean),
        ("birthDate", pl.String),
        ("birthLocation", pl.String),
        ("club", pl.String),
        ("districtName", pl.String),
        ("districtNum", pl.Int64),
        ("educationLevel", pl.String),
        ("email", pl.String),
        ("firstLastName", pl.String),
        ("firstName", pl.String),
        ("genitiveName", pl.String),
        ("id", pl.Int64),
        ("lastFirstName", pl.String),
        ("lastName", pl.String),
        ("numberOfVotes", pl.Int64),
        ("profession", pl.String),
        ("secondName", pl.String),
        ("voivodeship", pl.String),
        ("inactiveCause", pl.String),
        ("waiverDesc", pl.String),
        ("term", pl.Int64),
    ]
)


sittings_schema = pl.Schema(
    {
        "dates": pl.List(pl.String),
        "number": pl.Int64,
        "current": pl.Boolean,
        "title": pl.String,
    }
)


def fetch_deputies(
    client: SejmApiClient, term: int = CURRENT_TERM
) -> pl.DataFrame:
    """Fetches snapshot of deputies basic info. The API has no historical query - this is
    always the latest state. (The source asset restricted this to only run for "today" via
    partition-key validation; that's a scheduling concern, not a data-shape one, so it's
    dropped here - a future orchestration adapter decides when to call this.)
    """
    data = client.fetch_data(f"term{term}/MP")
    records = data.json()
    extra_keys = {k for row in records for k in row} - set(deputies_schema)
    if extra_keys:
        logger.warning(
            "Schema has changed: unexpected keys %s", sorted(extra_keys)
        )
    # implement notification on change
    return from_json(records, deputies_schema).with_columns(
        deputy_key=pl.concat_str(
            pl.col("id"), pl.lit(datetime.now(tz=WARSAW_TZ).date())
        ).map_elements(function=to_sha256, return_dtype=pl.String),
        term=pl.lit(term, dtype=pl.Int64),
    )


def fetch_sittings(
    client: SejmApiClient, term: int = CURRENT_TERM
) -> pl.DataFrame:
    """Raw data about proceedings"""
    data = client.fetch_data(f"term{term}/proceedings")
    return from_json(data.json(), sittings_schema).with_columns(
        term=pl.lit(term)
    )


def extract_sitting_days(sittings: pl.DataFrame, term: int) -> pl.DataFrame:
    """Extracted sittings dates, keyed by partition_key in format term_sittingNumber_date,
    e.g. 10_1_2023-11-21 (matches the key format statements.py/voting.py expect).
    """
    days = (
        sittings.select("dates", "number", "current")
        .filter(pl.col("number") != 0)  # future sittings has number 0
        .explode("dates")
        .with_columns(pl.col("dates").str.to_date())
    )

    return days.filter(
        pl.col("dates") <= datetime.now(tz=WARSAW_TZ)
    ).with_columns(
        partition_key=pl.concat_str(
            [pl.lit(str(term)), pl.col("number"), pl.col("dates")],
            separator="_",
        )
    )
