"""Fetching bilateral groups and teams"""

import polars as pl
from polars import Boolean, Int32, Int64, String, Struct

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import align_to_schema

schema_bilateral_groups = pl.Schema(
    {"appointmentDate": String, "engName": String, "id": Int64, "name": String}
)

schema_bilateral_group_details = pl.Schema(
    {
        "appointmentDate": String,
        "engName": String,
        "id": Int32,
        "members": Struct(
            {
                "club": String,
                "id": String,
                "membershipEnd": String,  # null for most members (still in the group)
                "membershipStart": String,
                "name": String,
                "senator": Boolean,
                "type": String,
            }
        ),
        "name": String,
        "term": Int64,
    }
)


def get_bilateral_groups(client: SejmApiClient, term: int) -> pl.DataFrame:
    response = client.fetch_data(endpoint="bilateralGroups", term=term)
    response.raise_for_status()
    bilateral_groups = align_to_schema(
        pl.DataFrame(response.json()), schema_bilateral_groups
    ).with_columns(term=pl.lit(term))
    return bilateral_groups


def get_bilateral_group_details(
    client: SejmApiClient, groupd_id: int, term: int
) -> pl.DataFrame:
    endpoint = f"bilateralGroups/{groupd_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    # members must be typed at construction: polars infers the struct fields from the first
    # member only, so a field missing there (membershipEnd, set for a few members) is dropped
    # before align_to_schema ever sees it.
    bilateral_group_details = align_to_schema(
        pl.DataFrame(
            response.json(),
            schema_overrides={"members": schema_bilateral_group_details["members"]},
        ).with_columns(term=pl.lit(term)),
        schema_bilateral_group_details,
    )
    return bilateral_group_details
