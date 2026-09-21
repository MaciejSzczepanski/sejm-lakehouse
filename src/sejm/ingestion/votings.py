from datetime import date, datetime
from zoneinfo import ZoneInfo

import polars as pl

from sejm.ingestion.client import SejmApiClient
from utils.polars_schema import align_to_schema

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

schema_voting = pl.Schema(
    [
        ("abstain", pl.Int64),
        ("againstAll", pl.Int64),
        ("date", pl.Datetime(time_unit="us")),
        ("description", pl.String),
        ("kind", pl.String),
        ("links", pl.List(pl.Struct({"href": pl.String, "rel": pl.String}))),
        ("majorityType", pl.String),
        ("majorityVotes", pl.Int64),
        ("no", pl.Int64),
        ("notParticipating", pl.Int64),
        ("present", pl.Int64),
        ("sitting", pl.Int64),
        ("sittingDay", pl.Int64),
        ("term", pl.Int64),
        ("title", pl.String),
        ("topic", pl.String),
        ("totalVoted", pl.Int64),
        (
            "votes",
            pl.List(
                pl.Struct(
                    {
                        "MP": pl.Int64,
                        "club": pl.String,
                        "firstName": pl.String,
                        "lastName": pl.String,
                        "listVotes": pl.List(
                            pl.Struct(
                                {"optionIndex": pl.String, "list_vote": pl.String}
                            )
                        ),
                        "secondName": pl.String,
                        "vote": pl.String,
                    }
                )
            ),
        ),
        ("votingNumber", pl.Int64),
        (
            "votingOptions",
            pl.List(
                pl.Struct(
                    {"option": pl.String, "optionIndex": pl.Int64, "votes": pl.Int64}
                )
            ),
        ),
        ("yes", pl.Int64),
    ]
)


def _parse_iso_datetime(value):
    if value is None or isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            # API czasem zwraca sufiks "Z"; fromisoformat wymaga offsetu.
            return datetime.fromisoformat(value.replace("Z", "+00:00"))  # noqa
        except ValueError:
            return None
    return value


def normalize_votes(record: dict) -> dict:
    """Normalize variable-width listVotes struct into a stable List[Struct] schema."""
    record["date"] = _parse_iso_datetime(record.get("date"))

    if "votes" not in record:
        return record

    for vote in record["votes"]:
        raw_list_votes = vote.pop("listVotes", None)
        if raw_list_votes:
            vote["listVotes"] = [
                {"optionIndex": int(k), "list_vote": v}
                for k, v in raw_list_votes.items()
            ]
        else:
            vote["listVotes"] = None

    return record


def list_voting_days(
    client: SejmApiClient, term: int | str, filter_past: bool = False
) -> list[str]:
    """Returns every 'term_proceeding_date' voting-day key the API currently reports for a
    term. Diffing this against already-known days and registering new partitions is a
    Dagster-instance-state concern, not ported here - a future orchestration adapter does
    that against this function's output.
    """
    response = client.fetch_data("votings", term=term)
    response.raise_for_status()

    days = [
        "_".join([str(term), str(x["proceeding"]), x["date"]]) for x in response.json()
    ]

    if filter_past:
        today = datetime.now(tz=WARSAW_TZ).date()
        days = [x for x in days if date.fromisoformat(x.split("_")[-1]) < today]

    return days


def fetch_voting_day(
    client: SejmApiClient, term: int | str, sitting: int | str, voting_date: date
) -> pl.DataFrame:
    """Fetches voting data for given day."""
    voting_list = client.fetch_data(f"votings/{sitting}", term=term)
    voting_list.raise_for_status()

    votings_sitting = pl.DataFrame(voting_list.json()).with_columns(
        pl.col("date").str.to_datetime(format="%Y-%m-%dT%H:%M:%S")
    )
    daily_votings_df = votings_sitting.filter(pl.col("date").dt.date() == voting_date)

    votings_daile_records = []
    for voting in daily_votings_df.iter_rows(named=True):
        response = client.fetch_data(
            f"votings/{sitting}/{voting['votingNumber']}", term=term
        )
        response.raise_for_status()
        votings_daile_records.append(normalize_votes(response.json()))

    df = pl.DataFrame(votings_daile_records, schema_overrides=schema_voting)
    df = align_to_schema(df, schema_voting)
    return df.with_columns(_loaded_at=pl.lit(datetime.now(tz=WARSAW_TZ)))
