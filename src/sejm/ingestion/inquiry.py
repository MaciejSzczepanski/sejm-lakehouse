import logging
from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import align_to_schema

logger = logging.getLogger(__name__)

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

InquiryKind = Literal["interpellations", "writtenQuestions"]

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
    modified_since: str | None = None,
    sent_date_from: str | None = None,
    sent_date_to: str | None = None,
    schema_overrides: pl.Schema | None = None,
) -> pl.DataFrame:
    if sent_date_from:
        try:
            date.fromisoformat(sent_date_from)
        except ValueError as e:
            raise ValueError("sent_date_from must be in YYYY-MM-DD format") from e
    if sent_date_to:
        try:
            date.fromisoformat(sent_date_to)
        except ValueError as e:
            raise ValueError("sent_date_to must be in YYYY-MM-DD format") from e
    if modified_since:
        try:
            datetime.fromisoformat(modified_since)
        except ValueError as e:
            raise ValueError(
                "modified_since must be an ISO datetime (YYYY-MM-DDTHH:MM), "
                "the Sejm API rejects a date-only value here"
            ) from e

    limit = 100
    offset = 0
    results = []
    while True:
        # Sejm API's actual query param names - distinct from this function's own snake_case
        # kwargs (verified against api.sejm.gov.pl/sejm.html: "since"/"till" filter on
        # sentDate, "modifiedSince" needs a full datetime not just a date). Omitted entirely
        # when unset - httpx serializes a None-valued param as an empty string rather than
        # dropping it, and the API 404s on an empty since/till/modifiedSince value.
        params: dict[str, int | str] = {"limit": limit, "offset": offset}
        if sent_date_from:
            params["since"] = sent_date_from
        if sent_date_to:
            params["till"] = sent_date_to
        if modified_since:
            params["modifiedSince"] = modified_since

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


def fetch_inquiry_day(
    client: SejmApiClient, kind: InquiryKind, term: int | str, sent_date: date
) -> pl.DataFrame:
    """Interpellations/writtenQuestions sent on `sent_date` for `term`, with each item's full
    body text joined in - mirrors statements.py's list-then-per-row-body-fetch shape. `since`/
    `till` scope the list call to exactly that day server-side, so every row returned here
    is guaranteed to already have a sentDate (and therefore a working /body endpoint)."""
    day_str = sent_date.isoformat()
    listing = fetch_inquires_list(
        client,
        kind,
        int(term),
        sent_date_from=day_str,
        sent_date_to=day_str,
        schema_overrides=_LIST_STRUCT_OVERRIDES,
    )
    if listing.is_empty():
        return align_to_schema(listing, schema_inquiry).with_columns(
            _loaded_at=pl.lit(datetime.now(tz=WARSAW_TZ))
        )

    bodies = [
        {
            "num": num,
            "body": fetch_inquire_text(client, f"{kind}/{num}/body", term=term),
        }
        for num in listing["num"].to_list()
    ]
    joined = listing.join(pl.DataFrame(bodies), on="num", how="left")
    df = align_to_schema(joined, schema_inquiry)
    return df.with_columns(_loaded_at=pl.lit(datetime.now(tz=WARSAW_TZ)))


def list_inquiry_sent_dates(
    client: SejmApiClient, kind: InquiryKind, term: int | str, filter_past: bool = False
) -> list[date]:
    """Every distinct sentDate the API currently reports for `term` (list-only scan, no body
    fetches) - used for one-off historical partition seeding, not per-partition materialization.
    Items without a sentDate yet (not yet forwarded to their recipient) are skipped; they
    surface later via find_modified_inquiry_dates once the API assigns them one."""
    df = fetch_inquires_list(
        client, kind, int(term), schema_overrides=_LIST_STRUCT_OVERRIDES
    )
    if df.is_empty() or "sentDate" not in df.columns:
        return []
    dates = (
        df.filter(pl.col("sentDate").is_not_null())["sentDate"]
        .str.to_date()
        .unique()
        .to_list()
    )
    if filter_past:
        today = datetime.now(tz=WARSAW_TZ).date()
        dates = [d for d in dates if d < today]
    return sorted(dates)


def find_modified_inquiry_dates(
    client: SejmApiClient, kind: InquiryKind, term: int | str, modified_since: str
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
