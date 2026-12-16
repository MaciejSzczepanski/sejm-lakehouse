import json
from typing import Any

import pytest

from sejm.ingestion.client import SejmApiClient
from sejm.ingestion.statements import fetch_statements_for_day, list_statements
from tests.ingestion.fakes import Answer, FakeApi

DAY = "10_71_2026-12-04"
PATH = "/sejm/term10/proceedings/71/2026-12-04/transcripts"


@pytest.fixture
def statements() -> list[dict[str, Any]]:
    return [
        {"num": 0, "name": "Marszałek", "memberID": 0, "unspoken": False},
        {"num": 1, "name": "Jan Kowalski", "memberID": 35, "unspoken": False},
    ]


def publish(api: FakeApi, statements: list[dict[str, Any]]) -> None:
    answer = {"proceedingNum": 71, "date": "2026-12-04", "statements": statements}
    api.on(PATH, Answer(text=json.dumps(answer)))


def test_day_without_a_published_transcript_has_no_statements(
    api: FakeApi, client: SejmApiClient
):
    publish(api, [])
    assert list_statements(client, DAY).is_empty()

    publish(api, [])
    assert fetch_statements_for_day(client, DAY).is_empty()


def test_listed_statements_are_the_ones_loaded(
    api: FakeApi, client: SejmApiClient, statements: list[dict[str, Any]]
):
    publish(api, statements)
    listed = list_statements(client, DAY)
    assert listed["num"].to_list() == [0, 1]
    assert len(api.requests) == 1, "the texts are not fetched"

    publish(api, statements)
    api.on(f"{PATH}/0", Answer(text="<p>Otwieram posiedzenie.</p>"))
    api.on(f"{PATH}/1", Answer(text="<p>Dziękuję.</p>"))
    loaded = fetch_statements_for_day(client, DAY)
    assert loaded["num"].to_list() == listed["num"].to_list()
    assert loaded["statement"].to_list() == [
        "<p>Otwieram posiedzenie.</p>",
        "<p>Dziękuję.</p>",
    ]
