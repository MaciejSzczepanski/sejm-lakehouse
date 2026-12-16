"""Fetching bilateral groups and teams"""

import polars as pl
from polars import Boolean, Int32, Int64, List, String, Struct

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import from_json

schema_bilateral_groups = pl.Schema(
    {"appointmentDate": String, "engName": String, "id": Int64, "name": String}
)

schema_bilateral_group_details = pl.Schema(
    {
        "appointmentDate": String,
        "engName": String,
        "id": Int32,
        "members": List(
            Struct(
                {
                    "club": String,
                    "id": String,
                    "membershipEnd": String,  # null for most members (still in the group)
                    "membershipStart": String,
                    "name": String,
                    # the member's mandate expired during the term
                    "mandateEnd": String,
                    "senator": Boolean,
                    "type": String,
                }
            )
        ),
        "name": String,
    }
)


def get_bilateral_groups(client: SejmApiClient, term: int) -> pl.DataFrame:
    response = client.fetch_data(endpoint="bilateralGroups", term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_bilateral_groups).with_columns(
        term=pl.lit(term)
    )


def get_bilateral_group_details(
    client: SejmApiClient, groupd_id: int, term: int
) -> pl.DataFrame:
    endpoint = f"bilateralGroups/{groupd_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return (
        from_json(response.json(), schema_bilateral_group_details)
        .explode("members", empty_as_null=False, keep_nulls=False)
        .with_columns(term=pl.lit(term, dtype=pl.Int64))
    )
