import polars as pl
from polars import Int32, Int64, List, String, Struct

from sejm.ingestion.client import SejmApiClient
from sejm.ingestion.config import CURRENT_TERM
from utils.hashing import to_sha256
from utils.polars_schema import from_json

schema_club = pl.Schema(
    {
        "email": String,
        "fax": String,
        "id": String,
        "members": List(
            Struct(
                {
                    "firstName": String,
                    "function": String,
                    "id": Int64,
                    "joinDate": String,
                    "lastName": String,
                }
            )
        ),
        "membersCount": Int32,
        "name": String,
        "phone": String,
    }
)

schema_club_members = pl.Schema(
    {
        "firstName": String,
        "function": String,
        "functions": List(
            Struct(
                {
                    "appointmentDate": String,
                    "dismissalDate": String,
                    "functionType": String,
                    "name": String,
                }
            )
        ),
        "id": Int64,
        "joinDate": String,
        "lastName": String,
        "leaveDate": String,
        "mandateExpired": String,
    }
)
schema_list_clubs = pl.Schema(
    {
        "email": String,
        "fax": String,
        "id": String,
        "members": List(
            Struct(
                {
                    "firstName": String,
                    "function": String,
                    "id": Int64,
                    "joinDate": String,
                    "lastName": String,
                }
            )
        ),
        "membersCount": Int64,
        "name": String,
        "phone": String,
    }
)


def fetch_clubs(
    client: SejmApiClient, term: int = CURRENT_TERM
) -> pl.DataFrame:
    """Fetch the list of clubs and the members of each club's executive committee"""
    response = client.fetch_data("clubs", term=term)
    response.raise_for_status()
    clubs = response.json()
    clubs_df = from_json(clubs, schema_list_clubs)
    clubs_df = (
        clubs_df.select(pl.exclude("phone", "email", "fax"))
        .rename({"id": "name_short"})
        # .explode("members", empty_as_null=True)
        # .unnest("members")
        # .rename({"id": "deputy_id"})
        .with_columns(term=pl.lit(term))
        .with_columns(
            club_key=pl.concat_str(
                "name_short", "term", separator="|"
            ).map_elements(to_sha256, return_dtype=pl.String)
        )
    )
    return clubs_df


def fetch_club_members(
    client: SejmApiClient, club_id: str, term: int = CURRENT_TERM
) -> pl.DataFrame:
    """Fetch the list of actual club members"""
    response = client.fetch_data(f"clubs/{club_id}", term=term)
    response.raise_for_status()
    club_members = (
        from_json(response.json(), schema_club)
        .explode("members", empty_as_null=False, keep_nulls=False)
        .rename({"id": "club_id"})
        .unnest("members")
        .rename({"id": "deputy_id"})
        .select(pl.exclude("phone", "email", "fax"))
    )
    return club_members


def fetch_club_detailed_members(
    client: SejmApiClient, club_id: str, term: int = CURRENT_TERM
) -> pl.DataFrame:
    """Fetch the list of club members across whole cadency"""
    endpoint = f"clubs/{club_id}/members"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    club_members = from_json(response.json(), schema_club_members)
    club_members = club_members.with_columns(club_id=pl.lit(club_id)).explode(
        "functions"
    )
    return club_members
