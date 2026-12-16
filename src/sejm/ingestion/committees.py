from collections.abc import Callable, Sequence

import polars as pl
from polars import Boolean, Int32, Int64, List, String, Struct

from sejm.ingestion.client import SejmApiClient, SejmApiNotFound
from utils.polars_schema import from_json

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
                    "mandateExpired": String,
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
                    "mandateExpired": String,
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

# One record per membership period: a deputy who left the committee and rejoined it has two
# records (same id, different joinDate). `functions` is the history of functions held within
# that period; `function` is the current one, absent once the period has ended.
schema_committee_members = pl.Schema(
    {
        "id": Int64,
        "firstName": String,
        "lastName": String,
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
        "joinDate": pl.Date,
        "leaveDate": pl.Date,
        "mandateExpired": pl.Date,
    }
)

schema_committee_sittings = pl.Schema(
    {
        "agenda": String,
        # mp3; rare, seen in a sitting without a video
        "audio": String,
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
                    "subcommittee": String,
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
        "video": List(
            Struct(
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
            )
        ),
    }
)


def fetch_committees_list(client: SejmApiClient, term: int) -> pl.DataFrame:
    """Fetch list of committees from Sejm API."""
    response = client.fetch_data(endpoint="committees", term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_committes_list)


def fetch_committee_details(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch details of a specific committee"""
    endpoint = f"committees/{committee_code}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_committee_details)


def fetch_committee_members(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch all members of a committee (or subcommittee) over the term, former ones included.

    Unlike `members` of committees/{code}, which lists only the current composition."""
    endpoint = f"committees/{committee_code}/members"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_committee_members).with_columns(
        committee_code=pl.lit(committee_code)
    )


def fetch_committee_sittings(
    client: SejmApiClient, committee_code: str, term: int
) -> pl.DataFrame:
    """Fetch all committee sittings"""
    endpoint = f"committees/{committee_code}/sittings"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_committee_sittings)


def fetch_committee_sitting_details(
    client: SejmApiClient, committee_code: str, sitting_id: int, term: int
) -> pl.DataFrame:
    """Fetch details of a specific committee sitting"""
    endpoint = f"committees/{committee_code}/sittings/{sitting_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return from_json(response.json(), schema_committee_sitting_details).explode("video")


def fetch_committee_html(
    client: SejmApiClient, committee_code: str, sitting_nr: int, term: int
) -> str | None:
    """Fetch HTML content of a committee page"""
    endpoint = f"committees/{committee_code}/sittings/{sitting_nr}/html"
    try:
        return client.fetch_data(endpoint, term).text
    except SejmApiNotFound:
        return None


async def fetch_committee_htmls(
    client: SejmApiClient,
    sittings: Sequence[tuple[str, int]],
    term: int,
    batch_size: int = 5,
    on_progress: Callable[[int, int], None] | None = None,
) -> list[str | None]:
    """Fetch HTML content for multiple committee sittings concurrently."""
    endpoints = [f"committees/{code}/sittings/{num}/html" for code, num in sittings]
    responses = await client.afetch_data(
        endpoints,
        term=term,
        batch_size=batch_size,
        ignore_not_found=True,
        on_progress=on_progress,
    )
    return [resp.text if resp is not None else None for resp in responses]
