import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import align_to_schema

print_schema = pl.Schema(
    {
        "attachments": pl.List(pl.String),
        "changeDate": pl.Datetime("ms"),
        "deliveryDate": pl.Date,
        "documentDate": pl.Date,
        "number": pl.String,
        "processPrint": pl.List(pl.String),
        "term": pl.Int64,
        "title": pl.String,
        "additionalPrints": pl.List(
            pl.Struct(
                {
                    "attachments": pl.List(pl.String),
                    "changeDate": pl.Datetime("ms"),
                    "deliveryDate": pl.Date,
                    "documentDate": pl.Date,
                    "number": pl.String,
                    "numberAssociated": pl.List(pl.String),
                    "processPrint": pl.List(pl.String),
                    "term": pl.Int64,
                    "title": pl.String,
                }
            )
        ),
    }
)


def fetch_prints(
    client: SejmApiClient,
    term: int,
) -> pl.DataFrame:
    """Fetch all prints from Sejm for given term"""
    response = client.fetch_data(endpoint="prints", term=term)
    response.raise_for_status()
    df = pl.DataFrame(response.json())
    df = align_to_schema(df, print_schema)
    return df


def fetch_print_details(
    client: SejmApiClient, term: int, print_nr: str
) -> pl.DataFrame:
    """Fetch info for given for given print"""
    endpoint = f"prints/{print_nr}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    df = pl.DataFrame(response.json())
    df = align_to_schema(df, print_schema)
    return df


def fetch_print_attachment(
    client: SejmApiClient, term: int, print_nr: str, attachment_id: str
) -> bytes:
    endpoint = f"prints/{print_nr}/attachments/{attachment_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return response.content
