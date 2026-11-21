import polars as pl
from polars import Boolean, Int32, Int64, List, String, Struct

from sejm.ingestion.client import SejmApiClient, SejmApiNotFound
from utils.polars_schema import align_to_schema

schema_committes_list = pl.Schema(
    {
        "appointmentDate": String,
        "code": String,
        "compositionDate": String,
        "members": List(
            Struct(
                {
                    "club": String,
                    "firstName": String,
                    "function": String,
                    "id": Int64,
                    "joinDate": String,
                    "lastFirstName": String,
                    "lastName": String,
                }
            )
        ),
        "name": String,
        "nameGenitive": String,
        "phone": String,
        "scope": String,
        "subCommittees": List(String),
        "type": String,
        "dismissalDate": String,
    }
)

schema_committee_details = pl.Schema(
    {
        "appointmentDate": String,
        "code": String,
        "compositionDate": String,
        "members": List(
            Struct(
                {
                    "club": String,
                    "firstName": String,
                    "function": String,
                    "id": Int64,
                    "joinDate": String,
                    "lastFirstName": String,
                    "lastName": String,
                }
            )
        ),
        "name": String,
        "nameGenitive": String,
        "phone": String,
        "scope": String,
        "subCommittees": List(String),
        "type": String,
    }
)

schema_committee_members = pl.Schema(
    {
        "firstName": String,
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
        "function": String,
    }
)

schema_committee_sittings = pl.Schema(
    {
        "agenda": String,
        "closed": Boolean,
        "code": String,
        "date": String,
        "endDateTime": String,
        "num": Int64,
        "remote": Boolean,
        "room": String,
        "startDateTime": String,
        "status": String,
        "video": List(
            Struct(
                {
                    "committee": String,
                    "description": String,
                    "endDateTime": String,
                    "playerLink": String,
                    "playerLinkIFrame": String,
                    "room": String,
                    "startDateTime": String,
                    "title": String,
                    "transcribe": Boolean,
                    "type": String,
                    "unid": String,
                    "videoLink": String,
                }
            )
        ),
        "comments": String,
        "jointWith": List(Struct({"code": String, "num": Int64})),
        "notes": String,
        "city": String,
    }
)

schema_committee_sitting_details = pl.Schema(
    {
        "agenda": String,
        "closed": Boolean,
        "code": String,
        "date": pl.Date,
        "endDateTime": pl.Datetime(time_unit="ms"),
        "id": String,
        "jointWith": List(Struct({"code": String, "num": Int32})),
        "num": Int32,
        "remote": Boolean,
        "room": String,
        "startDateTime": pl.Datetime(time_unit="ms"),
        "status": String,
        "video": Struct(
            {
                "committee": String,
                "description": String,
                "endDateTime": String,
                "playerLink": String,
                "playerLinkIFrame": String,
                "room": String,
                "startDateTime": pl.Datetime(time_unit="ms"),
                "title": String,
                "transcribe": Boolean,
                "type": String,
                "unid": String,
                "videoLink": String,
            }
        ),
    }
)


def fetch_committees_list(client: SejmApiClient, term: int) -> pl.DataFrame:
    """Fetch list of committees from Sejm API."""
    response = client.fetch_data(endpoint="committees", term=term)
    response.raise_for_status()
    committees = align_to_schema(
        pl.DataFrame(response.json()), schema_committes_list
    )
    return committees


def fetch_committee_details(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch details of a specific committee"""
    endpoint = f"committees/{committee_code}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    committee_details = align_to_schema(
        pl.DataFrame([response.json()]), schema_committee_details
    )
    return committee_details


def fetch_committee_members(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch members of a specific committee"""
    endpoint = f"committees/{committee_code}/members"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    committee_members = align_to_schema(
        pl.DataFrame(response.json()), schema_committee_members
    )
    return committee_members


def fetch_committee_sittings(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch all committee sittings"""
    endpoint = f"committees/{committee_code}/sittings"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    committee_sittings = align_to_schema(
        pl.DataFrame(response.json()), schema_committee_sittings
    )
    return committee_sittings


def fetch_committee_sitting_details(
    client: SejmApiClient, committee_code: str, sitting_id: int, term: int
) -> pl.DataFrame:
    """Fetch details of a specific committee sitting"""
    endpoint = f"committees/{committee_code}/sittings/{sitting_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    committee_sitting_details = align_to_schema(
        pl.DataFrame(response.json()), schema_committee_sitting_details
    )
    return committee_sitting_details


def fetch_committee_html(
    client: SejmApiClient, committee_code: str, sitting_nr: int, term: int
) -> str | None:
    """Fetch HTML content of a committee page"""
    endpoint = f"committees/{committee_code}/sittings/{sitting_nr}/html"
    try:
        return client.fetch_data(endpoint, term).text
    except SejmApiNotFound:
        return None
