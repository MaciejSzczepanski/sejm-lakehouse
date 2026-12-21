import json
from typing import Any

from sejm.ingestion.client import SejmApiClient
from sejm.ingestion.inquiry import (
    LISTING_PAGE_SIZE,
    InquiryKind,
    fetch_inquiries,
    fetch_inquiry_bodies,
)
from tests.ingestion.fakes import Answer, FakeApi

MODIFIED = "2026-03-20T22:00:00"


def listing_path(kind: InquiryKind) -> str:
    return f"/sejm/term10/{kind}"


def item(num: int, **fields: Any) -> dict[str, Any]:
    return {
        "num": num,
        "term": 10,
        "title": "Interpelacja w sprawie testów",
        "receiptDate": "2026-01-02",
        "sentDate": "2026-01-05",
        "lastModified": MODIFIED,
        "links": [{"href": "https://api.test/body", "rel": "body"}],
        **fields,
    }


def repeat() -> dict[str, Any]:
    """A repeated interpellation with the fields of its own and some it shares."""
    return {
        "num": 1,
        "term": 10,
        "title": "Interpelacja w sprawie testów",
        "receiptDate": "2026-02-10",
        "sentDate": "2026-02-12",
        "lastModified": MODIFIED,
        "links": [],
        "replies": [{"key": "ABC", "receiptDate": "2026-03-01", "prolongation": False}],
    }


def queue_listing(
    api: FakeApi, kind: InquiryKind, *pages: list[dict[str, Any]]
) -> None:
    api.on(
        listing_path(kind),
        *(Answer(text=json.dumps(page)) for page in pages),
        Answer(text="[]"),
    )


def test_repeated_interpellation_is_kept(api: FakeApi, client: SejmApiClient):
    queue_listing(
        api,
        "interpellations",
        [item(1, repeatedInterpellation=[repeat()]), item(2)],
    )
    df = fetch_inquiries(client, "interpellations", 10)

    repeated, plain = df["repeated_interpellation"].to_list()
    assert plain is None
    assert [r["receiptDate"] for r in repeated] == ["2026-02-10"]
    assert repeated[0]["replies"][0]["receiptDate"] == "2026-03-01"


def test_written_questions_have_no_repeats(api: FakeApi, client: SejmApiClient):
    # raw.written_questions has no such column, and the insert by name would fail on it.
    queue_listing(api, "writtenQuestions", [item(1)])
    df = fetch_inquiries(client, "writtenQuestions", 10)
    assert "repeated_interpellation" not in df.columns


def test_listing_is_read_to_the_empty_page(api: FakeApi, client: SejmApiClient):
    queue_listing(api, "interpellations", [item(1), item(2)], [item(3)])
    df = fetch_inquiries(client, "interpellations", 10)

    assert df["num"].to_list() == [1, 2, 3]
    assert df["interpellation_key"].n_unique() == 3
    offsets = [request.url.params["offset"] for _, request in api.requests]
    assert offsets == ["0", str(LISTING_PAGE_SIZE), str(2 * LISTING_PAGE_SIZE)]


def test_bodies_with_progress_at_the_step_and_the_end(
    api: FakeApi, client: SejmApiClient
):
    for num in (1, 2, 4):
        api.on(
            f"/sejm/term10/writtenQuestions/{num}/body", Answer(text=f"<p>{num}</p>")
        )
    progress: list[tuple[int, int]] = []
    df = fetch_inquiry_bodies(
        client,
        "writtenQuestions",
        10,
        [1, 2, 4],
        progress_every=2,
        on_progress=lambda done, total: progress.append((done, total)),
    )
    assert df.rows() == [
        ("written_question", 10, num, f"<p>{num}</p>") for num in (1, 2, 4)
    ]
    assert progress == [(2, 3), (3, 3)]


def test_no_bodies_to_fetch(api: FakeApi, client: SejmApiClient):
    df = fetch_inquiry_bodies(client, "interpellations", 10, [])
    assert df.is_empty()
    assert df.columns == ["kind", "term", "num", "body_html"]
    assert api.requests == []
