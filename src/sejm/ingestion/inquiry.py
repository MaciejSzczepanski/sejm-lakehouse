import logging
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import polars as pl
import sqlalchemy as sa

from sejm.ingestion.client import SejmApiClient
from utils.hashing import to_sha256
from utils.polars_schema import align_to_schema

logger = logging.getLogger(__name__)

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

InquiryKind = Literal["interpellations", "writtenQuestions"]
# NIE SĄ identyczne
# interpellations and writtenQuestions are the same shape end-to-end (verified against real
# API output for both) - one schema, one set of fetch functions, parameterized by `kind`.
schema_inquiry = pl.Schema(
    [
        ("num", pl.Int64),
        ("term", pl.Int64),
        ("title", pl.String),
        ("receiptDate", pl.Date),
        ("sentDate", pl.Date),
        ("lastModified", pl.Datetime(time_unit="us")),
        ("answerDelayedDays", pl.Int64),
        ("from", pl.List(pl.String)),
        ("to", pl.List(pl.String)),
        ("links", pl.List(pl.Struct({"href": pl.String, "rel": pl.String}))),
        (
            "recipientDetails",
            pl.List(
                pl.Struct(
                    {
                        "answerDelayedDays": pl.Int64,
                        "name": pl.String,
                        "sent": pl.String,
                    }
                )
            ),
        ),
        (
            "replies",
            pl.List(
                pl.Struct(
                    {
                        "attachments": pl.List(
                            pl.Struct(
                                {
                                    "URL": pl.String,
                                    "lastModified": pl.String,
                                    "name": pl.String,
                                }
                            )
                        ),
                        "from": pl.String,
                        "key": pl.String,
                        "lastModified": pl.String,
                        "links": pl.List(
                            pl.Struct({"href": pl.String, "rel": pl.String})
                        ),
                        "onlyAttachment": pl.Boolean,
                        "prolongation": pl.Boolean,
                        "receiptDate": pl.String,
                    }
                )
            ),
        ),
        ("body", pl.String),
    ]
)

# Only the List/Struct columns need steering at raw dict->DataFrame construction time (some
# rows have empty lists like `replies: []`, which polars would otherwise infer as
# List(Null), clashing with other rows' populated List(Struct) rows in the same batch).
# Date/Datetime columns are deliberately excluded here: the API returns those as plain
# strings, and forcing a Date/Datetime dtype at construction time fails outright (polars
# doesn't parse strings while appending into a typed builder - only .cast() does). Those get
# cast from string via align_to_schema/an explicit .cast() downstream instead.
_LIST_STRUCT_OVERRIDES = pl.Schema(
    {
        name: dtype
        for name, dtype in schema_inquiry.items()
        if isinstance(dtype, (pl.List, pl.Struct))
    }
)


def fetch_inquires_list(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int,
    modified_since: datetime | None = None,
    sent_date_from: datetime | None = None,
    sent_date_to: datetime | None = None,
    schema_overrides: pl.Schema | None = None,
) -> pl.DataFrame:

    limit = 100
    offset = 0
    results = []
    while True:
        # Sejm API's actual query param names - distinct from this function's own snake_case
        # kwargs (verified against api.sejm.gov.pl/sejm.html: "since"/"till" filter on
        # sentDate, "modifiedSince" needs a full datetime not just a date). Omitted entirely
        # when unset - httpx serializes a None-valued param as an empty string rather than
        # dropping it, and the API 404s on an empty since/till/modifiedSince value.
        params: dict[str, int | datetime | str] = {
            "limit": limit,
            "offset": offset,
        }
        if sent_date_from:
            params["since"] = sent_date_from.strftime("%Y-%m-%dT%H:%M:%S")
        if sent_date_to:
            params["till"] = sent_date_to.strftime("%Y-%m-%dT%H:%M:%S")
        if modified_since:
            params["modifiedSince"] = modified_since.strftime(
                "%Y-%m-%dT%H:%M:%S"
            )

        payload = client.fetch_data(kind, term=term, params=params).json()
        if payload:
            results.extend(payload)
        else:
            break
        offset += limit
        logger.debug("fetched %d %s so far (term=%s)", offset, kind, term)
    return pl.DataFrame(results, schema_overrides=schema_overrides)


def fetch_inquire_text(
    client: SejmApiClient, endpoint: str, term: int | str | None = None
) -> str:
    """Fetch a relative endpoint (e.g. 'interpellations/{num}/body') scoped to `term`.

    Deliberately takes a relative endpoint, not one of the API's own absolute `links` URLs -
    passing an absolute URL through `client.fetch_data` would double up the base URL.
    """
    return client.fetch_data(endpoint, term=term).text


def fetch_inquiry_term(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int,
    engine: sa.engine.Engine,
    fetch_text: bool = True,
):
    """Fetch inquries for given term and kind. Use max last_modified from db to fetch only new ones."""
    inquiry_tables = {
        "interpellations": "interpellations",
        "writtenQuestions": "written_questions",
    }
    table = inquiry_tables[kind]
    sql = f"""SELECT MAX(last_modified) FROM raw.{table} WHERE term=:term"""
    last_modified = None
    with engine.connect() as conn:
        sql = sa.text(sql)
        last_modified: datetime | None = conn.execute(
            sql, {"kind": kind, "term": term}
        ).scalar()
    if last_modified:
        last_modified = last_modified + timedelta(seconds=1)
    listing = fetch_inquires_list(
        client, kind, term, modified_since=last_modified
    )
    if listing.is_empty():
        return
    # once downloaded inquiry text doesn't change
    if fetch_text:
        bodies = pl.DataFrame(
            [
                {
                    "num": num,
                    "body": fetch_inquire_text(
                        client, f"{kind}/{num}/body", term=term
                    ),
                }
                for num in listing.explode("links", empty_as_null=True)
                .unnest("links")
                .filter(pl.col("rel") == "body")["num"]
                .unique()
                .to_list()
            ]
        )
        listing = listing.join(bodies, how="left", on="num")

    listing = align_to_schema(listing, target_schema=schema_inquiry)
    listing = listing.with_columns(
        pl.concat_str(pl.col("num"), pl.col("term"), separator="|")
        .map_elements(function=to_sha256, return_dtype=pl.String)
        .alias(f"{table[:-1]}_key")
    )
    return listing


def find_modified_inquiry_dates(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int | str,
    modified_since: datetime,
) -> list[date]:
    """sentDates of items modified since `modified_since` (ISO datetime) - drives the daily
    freshness check. Covers both brand-new items (lastModified ~ creation time) and late
    replies added to previously-ingested days, in one query."""
    df = fetch_inquires_list(
        client,
        kind,
        int(term),
        modified_since=modified_since,
        schema_overrides=_LIST_STRUCT_OVERRIDES,
    )
    if df.is_empty() or "sentDate" not in df.columns:
        return []
    dates = (
        df.filter(pl.col("sentDate").is_not_null())["sentDate"]
        .str.to_date()
        .unique()
        .to_list()
    )
    return sorted(dates)
