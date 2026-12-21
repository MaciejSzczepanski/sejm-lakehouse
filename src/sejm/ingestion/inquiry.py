import logging
from collections.abc import Callable, Sequence
from typing import Literal
from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.hashing import to_sha256
from utils.polars_schema import from_json

logger = logging.getLogger(__name__)

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

InquiryKind = Literal["interpellations", "writtenQuestions"]
# raw.<table> the listing of each kind is stored in
INQUIRY_TABLES: dict[InquiryKind, str] = {
    "interpellations": "interpellations",
    "writtenQuestions": "written_questions",
}
# What each kind is called in the lake (raw.inquiry_bodies.kind)
INQUIRY_CODES: dict[InquiryKind, str] = {
    "interpellations": "interpellation",
    "writtenQuestions": "written_question",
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
                    "links": pl.List(pl.Struct({"href": pl.String, "rel": pl.String})),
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


def fetch_inquiries(
    client: SejmApiClient, kind: InquiryKind, term: int
) -> pl.DataFrame:
    """Every inquiry of the term, as the API has it now.

    Not only those modified since the last load: answerDelayedDays grows day by day, and a
    repeated interpellation may get its answer, without a change of the inquiry's lastModified.
    """
    offset = 0
    results = []
    while page := client.fetch_data(
        kind, term=term, params={"limit": LISTING_PAGE_SIZE, "offset": offset}
    ).json():
        results.extend(page)
        offset += LISTING_PAGE_SIZE
        logger.debug("fetched %d %s so far (term=%s)", len(results), kind, term)
    return from_json(results, INQUIRY_SCHEMAS[kind]).with_columns(
        pl.concat_str(pl.col("num"), pl.col("term"), separator="|")
        .map_elements(function=to_sha256, return_dtype=pl.String)
        .alias(f"{INQUIRY_CODES[kind]}_key")
    )


def fetch_inquiry_bodies(
    client: SejmApiClient,
    kind: InquiryKind,
    term: int,
    nums: Sequence[int],
    progress_every: int = 100,
    on_progress: Callable[[int, int], None] | None = None,
) -> pl.DataFrame:
    """The text (HTML) of the given inquiries, a request each. `on_progress` gets (fetched,
    total) every `progress_every` of them and after the last one."""
    bodies = []
    for done, num in enumerate(nums, start=1):
        # A relative endpoint, not the listing's own absolute link: fetch_data adds the base URL.
        bodies.append(client.fetch_data(f"{kind}/{num}/body", term=term).text)
        if on_progress is not None and (
            done % progress_every == 0 or done == len(nums)
        ):
            on_progress(done, len(nums))
    return pl.DataFrame(
        {"num": nums, "body_html": bodies},
        schema={"num": pl.Int64, "body_html": pl.String},
    ).select(
        pl.lit(INQUIRY_CODES[kind]).alias("kind"),
        pl.lit(term, dtype=pl.Int64).alias("term"),
        "num",
        "body_html",
    )
