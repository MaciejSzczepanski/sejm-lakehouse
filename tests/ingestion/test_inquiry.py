import json
from datetime import datetime
from typing import Any

import httpx
import pytest

from sejm.ingestion.client import SejmApiClient
from sejm.ingestion.inquiry import (
    InquiryKind,
    fetch_inquiries_list,
    fetch_inquiry_term,
)
from tests.ingestion.fakes import Answer, FakeApi

STORED = datetime.fromisoformat("2026-03-10T12:00:00")
BEFORE = "2026-03-01T22:00:00"
AFTER = "2026-03-20T22:00:00"


def listing_path(kind: InquiryKind) -> str:
    return f"/sejm/term10/{kind}"


def item(num: int, last_modified: str, **fields: Any) -> dict[str, Any]:
    return {
        "num": num,
        "term": 10,
        "title": "Interpelacja w sprawie testów",
        "receiptDate": "2026-01-02",
        "sentDate": "2026-01-05",
        "lastModified": last_modified,
        "links": [{"href": "https://api.test/body", "rel": "body"}],
        **fields,
    }


def repeat(last_modified: str) -> dict[str, Any]:
    """A repeated interpellation with the fields of its own and some it shares."""
    return {
        "num": 1,
        "term": 10,
        "title": "Interpelacja w sprawie testów",
        "receiptDate": "2026-02-10",
        "sentDate": "2026-02-12",
        "lastModified": last_modified,
        "links": [],
        "replies": [{"key": "ABC", "receiptDate": "2026-03-01", "prolongation": False}],
    }


def queue_listing(api: FakeApi, kind: InquiryKind, *items: dict[str, Any]) -> None:
    api.on(listing_path(kind), Answer(text=json.dumps(items)), Answer(text="[]"))


def listing_params(api: FakeApi, kind: InquiryKind) -> list[httpx.QueryParams]:
    return [
        request.url.params
        for _, request in api.requests
        if request.url.path == listing_path(kind)
    ]


def test_repeated_interpellation_is_kept(api: FakeApi, client: SejmApiClient):
    queue_listing(
        api,
        "interpellations",
        item(1, AFTER, repeatedInterpellation=[repeat(AFTER)]),
        item(2, AFTER),
    )
    df = fetch_inquiries_list(client, "interpellations", 10)

    repeated, plain = df["repeated_interpellation"].to_list()
    assert plain is None
    assert [r["receiptDate"] for r in repeated] == ["2026-02-10"]
    assert repeated[0]["replies"][0]["receiptDate"] == "2026-03-01"


def test_written_questions_have_no_repeats(api: FakeApi, client: SejmApiClient):
    # raw.written_questions has no such column, and the insert by name would fail on it.
    queue_listing(api, "writtenQuestions", item(1, AFTER))
    df = fetch_inquiries_list(client, "writtenQuestions", 10)
    assert "repeated_interpellation" not in df.columns


def test_interpellation_with_a_newer_repeat_is_fetched(
    api: FakeApi, client: SejmApiClient
):
    queue_listing(
        api,
        "interpellations",
        item(1, BEFORE, repeatedInterpellation=[repeat(AFTER)]),
        item(2, BEFORE, repeatedInterpellation=[repeat(BEFORE)]),
        item(3, BEFORE),
        item(4, AFTER),
        item(5, STORED.isoformat()),
    )
    df = fetch_inquiry_term(client, "interpellations", 10, last_modified=STORED)

    assert df is not None
    assert sorted(df["num"]) == [1, 4]
    assert all(
        "modifiedSince" not in params
        for params in listing_params(api, "interpellations")
    )
    # Texts only of what is going to be stored.
    bodies = [url for url in api.urls if url.endswith("/body")]
    assert sorted(bodies) == [
        "https://api.test/sejm/term10/interpellations/1/body",
        "https://api.test/sejm/term10/interpellations/4/body",
    ]


def test_first_load_takes_every_interpellation(api: FakeApi, client: SejmApiClient):
    queue_listing(api, "interpellations", item(1, BEFORE), item(2, AFTER))
    df = fetch_inquiry_term(client, "interpellations", 10, fetch_text=False)
    assert df is not None
    assert sorted(df["num"]) == [1, 2]


def test_progress_is_reported_at_the_step_and_the_end(
    api: FakeApi, client: SejmApiClient
):
    queue_listing(api, "interpellations", *(item(num, AFTER) for num in range(1, 4)))
    progress: list[tuple[int, int]] = []
    fetch_inquiry_term(
        client,
        "interpellations",
        10,
        progress_every=2,
        on_progress=lambda done, total: progress.append((done, total)),
    )
    assert progress == [(2, 3), (3, 3)]


def test_written_questions_are_filtered_by_the_api(api: FakeApi, client: SejmApiClient):
    queue_listing(api, "writtenQuestions", item(1, AFTER))
    fetch_inquiry_term(client, "writtenQuestions", 10, last_modified=STORED)
    assert {
        params["modifiedSince"] for params in listing_params(api, "writtenQuestions")
    } == {"2026-03-10T12:00:01"}


@pytest.mark.parametrize("kind", ["interpellations", "writtenQuestions"])
def test_nothing_modified(api: FakeApi, client: SejmApiClient, kind: InquiryKind):
    api.on(listing_path(kind), Answer(text="[]"))
    assert fetch_inquiry_term(client, kind, 10, last_modified=STORED) is None
