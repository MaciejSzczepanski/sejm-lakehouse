from datetime import datetime

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import from_json

_additional_print = {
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
                    **_additional_print,
                    # Rare: print 1381 of term 9 has its opinions here, a level deeper.
                    "additionalPrints": pl.List(pl.Struct(_additional_print)),
                }
            )
        ),
    }
)


processes_schema = pl.Schema(
    [
        ("UE", pl.String),
        ("changeDate", pl.Datetime(time_unit="ms")),
        ("closureDate", pl.Date),
        ("documentDate", pl.Date),
        ("documentType", pl.String),
        (
            "links",
            pl.List(pl.Struct({"href": pl.String, "rel": pl.String})),
        ),
        ("number", pl.String),
        ("passed", pl.Boolean),
        ("processStartDate", pl.Date),
        ("shortenProcedure", pl.Boolean),
        ("term", pl.Int64),
        ("title", pl.String),
        ("urgencyStatus", pl.String),
        ("webGeneratedDate", pl.Datetime(time_unit="ms")),
        ("description", pl.String),
        ("documentTypeEnum", pl.String),
        ("titleFinal", pl.String),
        ("comments", pl.String),
        ("ELI", pl.String),
        ("address", pl.String),
        ("displayAddress", pl.String),
        ("printsConsideredJointly", pl.List(pl.String)),
    ]
)

# Corrections and errata to the prints of a process or of one of its stages.
_other_documents = pl.List(
    pl.Struct(
        {
            "number": pl.String,
            "registeredDate": pl.String,
            "documentDate": pl.String,
            "title": pl.String,
        }
    )
)

process_details_schema = pl.Schema(
    [
        ("UE", pl.String),
        ("changeDate", pl.Datetime(time_unit="ms")),
        ("closureDate", pl.String),
        ("description", pl.String),
        ("documentDate", pl.String),
        ("documentType", pl.String),
        ("documentTypeEnum", pl.String),
        ("legislativeCommittee", pl.Boolean),
        ("links", pl.List(pl.Struct({"href": pl.String, "rel": pl.String}))),
        ("number", pl.String),
        ("passed", pl.Boolean),
        ("principleOfSubsidiarity", pl.Boolean),
        ("processStartDate", pl.Date),
        ("shortenProcedure", pl.Boolean),
        (
            "stages",
            pl.List(
                pl.Struct(
                    {
                        "children": pl.List(
                            pl.Struct(
                                {
                                    "date": pl.Date,
                                    "stageName": pl.String,
                                    "minorityMotions": pl.Int64,
                                    "printNumber": pl.String,
                                    "proposal": pl.String,
                                    "rapporteurID": pl.String,
                                    "rapporteurName": pl.String,
                                    "reportFile": pl.String,
                                    "stageType": pl.String,
                                    "subCommittee": pl.Boolean,
                                    "committeeCode": pl.String,
                                    "comment": pl.String,
                                    "otherDocuments": _other_documents,
                                    "reportDate": pl.Date,
                                    "remarks": pl.String,
                                    "type": pl.String,
                                    "voting": pl.Struct(
                                        {
                                            "abstain": pl.Int64,
                                            "date": pl.Datetime(time_unit="ms"),
                                            "description": pl.String,
                                            "kind": pl.String,
                                            "links": pl.List(
                                                pl.Struct(
                                                    {
                                                        "href": pl.String,
                                                        "rel": pl.String,
                                                    }
                                                )
                                            ),
                                            "majorityType": pl.String,
                                            "majorityVotes": pl.Int64,
                                            "no": pl.Int64,
                                            "notParticipating": pl.Int64,
                                            "present": pl.Int64,
                                            "sitting": pl.Int64,
                                            "sittingDay": pl.Int64,
                                            "term": pl.Int64,
                                            "title": pl.String,
                                            "topic": pl.String,
                                            "totalVoted": pl.Int64,
                                            "votingNumber": pl.Int64,
                                            "yes": pl.Int64,
                                        }
                                    ),
                                }
                            )
                        ),
                        "date": pl.Date,
                        "stageName": pl.String,
                        "comment": pl.String,
                        "decision": pl.String,
                        "sittingNum": pl.Int64,
                        "stageType": pl.String,
                        "printNumber": pl.String,
                        "title": pl.String,
                        "textAfter3": pl.String,
                        "position": pl.String,
                        "omittedInconsistent": pl.Boolean,
                        "organ": pl.String,
                        # days a reading was continued on
                        "continuedOn": pl.List(pl.String),
                        "otherDocuments": _other_documents,
                    }
                )
            ),
        ),
        ("term", pl.Int64),
        ("title", pl.String),
        ("urgencyStatus", pl.String),
        ("webGeneratedDate", pl.Datetime(time_unit="ms")),
        ("ELI", pl.String),
        ("address", pl.String),
        ("comments", pl.String),
        ("displayAddress", pl.String),
        ("printsConsideredJointly", pl.List(pl.String)),
        ("titleFinal", pl.String),
        ("rclLink", pl.String),
        ("rclNum", pl.String),
        ("otherDocuments", _other_documents),
    ]
)


def fetch_prints(
    client: SejmApiClient,
    term: int,
) -> pl.DataFrame:
    """Fetch all prints from Sejm for given term"""
    response = client.fetch_data(endpoint="prints", term=term)
    response.raise_for_status()
    return from_json(response.json(), print_schema)


def fetch_print_details(
    client: SejmApiClient, term: int, print_nr: str
) -> pl.DataFrame:
    """Fetch info for given for given print"""
    endpoint = f"prints/{print_nr}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return from_json(response.json(), print_schema)


def fetch_print_attachment(
    client: SejmApiClient, term: int, print_nr: str, attachment_id: str
) -> bytes:
    endpoint = f"prints/{print_nr}/attachments/{attachment_id}"
    response = client.fetch_data(endpoint=endpoint, term=term)
    response.raise_for_status()
    return response.content


def fetch_processes_list(
    client: SejmApiClient,
    term: int,
    last_modified: datetime | None = None,
) -> pl.DataFrame:
    """List the processes of a term, only those changed after last_modified if given.

    The filter runs here on change_date, not in the API: the endpoint takes modifiedSince
    (strictly later), but the public docs don't show it, and the whole list is a few pages
    anyway; what costs is fetching the details of each process.
    """
    output = []
    offset = 0
    limit = 500
    while True:
        response = client.fetch_data(
            endpoint="processes",
            term=term,
            params={"limit": limit, "offset": offset},
        )
        results = response.json()
        if not results:
            break
        output.append(from_json(results, processes_schema))
        offset += limit
    if not output:
        return from_json([], processes_schema)
    processes = pl.concat(output).with_columns(term=pl.lit(term, dtype=pl.Int64))
    if last_modified is not None:
        processes = processes.filter(pl.col("change_date") > last_modified)
    return processes


def fetch_process_details(
    client: SejmApiClient,
    term: int,
    process_id: str,
) -> pl.DataFrame:
    endpoint = f"processes/{process_id}"
    response = client.fetch_data(endpoint, term)
    return from_json(response.json(), process_details_schema)
