import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import from_json

bill_schema = pl.Schema(
    {
        "term": pl.Int64,
        "number": pl.String,
        "print": pl.String,
        "title": pl.String,
        "description": pl.String,
        "applicantType": pl.String,
        "submissionType": pl.String,
        "status": pl.String,
        "dateOfReceipt": pl.Date,
        "withdrawnDate": pl.Date,
        "euRelated": pl.Boolean,
        "publicConsultation": pl.Boolean,
        "publicConsultationStartDate": pl.Date,
        "publicConsultationEndDate": pl.Date,
        "consultationResults": pl.Boolean,
        "sendersNumber": pl.String,
    }
)


def fetch_bills(client: SejmApiClient, term: int, page_size: int = 500) -> pl.DataFrame:
    """Fetch every bill and draft resolution submitted to the Sejm in the given term.

    The endpoint pages with limit/offset (default limit 50); sorting by number keeps the
    pages stable while paging.
    """
    records: list[dict] = []
    offset = 0
    while True:
        response = client.fetch_data(
            endpoint="bills",
            term=term,
            params={"limit": page_size, "offset": offset, "sort": "number"},
        )
        page = response.json()
        records.extend(page)
        if len(page) < page_size:
            break
        offset += page_size
    return from_json(records, bill_schema)
