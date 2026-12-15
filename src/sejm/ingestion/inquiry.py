import logging
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.hashing import to_sha256
from utils.polars_schema import from_json

logger = logging.getLogger(__name__)

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

InquiryKind = Literal["interpellations", "writtenQuestions"]
# raw.<table> each kind is stored in
INQUIRY_TABLES: dict[InquiryKind, str] = {
    "interpellations": "interpellations",
    "writtenQuestions": "written_questions",
}
# Items per listing request: a whole term of interpellations is some 45 requests.
LISTING_PAGE_SIZE = 500

_replies_dtype = pl.List(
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
            "links": pl.List(pl.Struct({"href": pl.String, "rel": pl.String})),
            "onlyAttachment": pl.Boolean,
            "prolongation": pl.Boolean,
            "receiptDate": pl.String,
        }
    )
)

# Both kinds share this shape; interpellations have one field more (schema_interpellation).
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
        ("replies", _replies_dtype),
        ("body", pl.String),
    ]
)

# An author not satisfied with the answer may ask again (ponowna interpelacja); a written
# question can't be repeated. The repeat keeps the number, title, authors and recipients, so
# only what is its own is kept. Once there is one, the API's top-level sentDate is the
# repeat's: when the interpellation itself was sent is left in recipientDetails.
schema_interpellation = pl.Schema(
    {
        **schema_inquiry,
        "repeatedInterpellation": pl.List(
            pl.Struct(
                {
                    "receiptDate": pl.String,
                    "sentDate": pl.String,
                    "lastModified": pl.String,
                    "links": pl.List(
                        pl.Struct({"href": pl.String, "rel": pl.String})
                    ),
                    "replies": _replies_dtype,
                }
            )
        ),
    }
)

INQUIRY_SCHEMAS: dict[InquiryKind, pl.Schema] = {
    "interpellations": schema_interpellation,
    "writtenQuestions": schema_inquiry,
}


def fetch_inquiries_list(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int,
    modified_since: datetime | None = None,
    sent_date_from: datetime | None = None,
    sent_date_to: datetime | None = None,
) -> pl.DataFrame:

    limit = LISTING_PAGE_SIZE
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
    return from_json(results, INQUIRY_SCHEMAS[kind])


def fetch_modified_inquiries(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int,
    last_modified: datetime | None = None,
) -> pl.DataFrame:
    """Listing of the inquiries modified after `last_modified` (all of them when None).

    `modifiedSince` looks only at the inquiry's own lastModified, which a repeated
    interpellation or an answer to it doesn't always move. So interpellations are listed whole
    and compared here, with the repeats' lastModified taken into account.
    """
    if last_modified is None:
        return fetch_inquiries_list(client, kind, term)
    if kind == "writtenQuestions":
        return fetch_inquiries_list(
            client,
            kind,
            term,
            modified_since=last_modified + timedelta(seconds=1),
        )
    repeat_modified = (
        pl.col("repeated_interpellation")
        .list.eval(pl.element().struct.field("lastModified"))
        .list.max()
        .str.to_datetime(time_unit="us")
    )
    return fetch_inquiries_list(client, kind, term).filter(
        pl.max_horizontal("last_modified", repeat_modified) > last_modified
    )


def fetch_inquiry_text(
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
    last_modified: datetime | None = None,
    fetch_text: bool = True,
):
    """Fetch inquiries for given term and kind. `last_modified` is the newest lastModified
    already stored (None when nothing is), so only items modified after it are returned and
    have their text fetched."""
    table = INQUIRY_TABLES[kind]
    listing = fetch_modified_inquiries(client, kind, term, last_modified)
    if listing.is_empty():
        return
    # once downloaded inquiry text doesn't change
    if fetch_text:
        bodies = pl.DataFrame(
            [
                {
                    "num": num,
                    "body": fetch_inquiry_text(
                        client, f"{kind}/{num}/body", term=term
                    ),
                }
                for num in listing.explode("links", empty_as_null=True)
                .unnest("links")
                .filter(pl.col("rel") == "body")["num"]
                .unique()
                .to_list()
            ],
            schema={"num": pl.Int64, "body": pl.String},
        )
        listing = listing.drop("body").join(bodies, how="left", on="num")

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
    replies added to previously-ingested days, in one query. A change of nothing but a
    repeated interpellation can be missing here (see fetch_modified_inquiries): it is loaded
    with the next change of any other."""
    df = fetch_inquiries_list(
        client,
        kind,
        int(term),
        modified_since=modified_since,
    )
    if df.is_empty():
        return []
    dates = (
        df.filter(pl.col("sent_date").is_not_null())["sent_date"]
        .unique()
        .to_list()
    )
    return sorted(dates)
