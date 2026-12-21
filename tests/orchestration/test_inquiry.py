from pathlib import Path

import dagster as dg
import polars as pl
import pytest

from orchestration.assets.sejm.raw import inquiry as module
from orchestration.resources import PolarsDuckLakeIOManager, SejmApiResource
from sejm.ingestion.inquiry import INQUIRY_CODES
from tests.orchestration.fakes import FileLake

BODY = '[{"href": "https://api.test/body", "rel": "body"}]'


@pytest.fixture
def lake(tmp_path: Path) -> FileLake:
    lake = FileLake(path=str(tmp_path / "lake.duckdb"))
    with lake.connect() as con:
        con.execute("CREATE SCHEMA raw")
        for table in ("interpellations", "written_questions"):
            con.execute(
                f"CREATE TABLE raw.{table} (num BIGINT, term BIGINT, links JSON, "
                "_loaded_at TIMESTAMPTZ, _dagster_partition_key VARCHAR)"
            )
        con.execute(
            "CREATE TABLE raw.inquiry_bodies (kind VARCHAR, term BIGINT, num BIGINT, "
            "body_html VARCHAR, _loaded_at TIMESTAMPTZ, _dagster_partition_key VARCHAR)"
        )
    return lake


def materialize(lake: FileLake, asset: dg.AssetsDefinition) -> bool:
    result = dg.materialize(
        [asset],
        partition_key="10",
        resources={
            "sejm_api": SejmApiResource(),
            "lake": lake,
            "lake_io_manager": PolarsDuckLakeIOManager(lake=lake),
        },
        raise_on_error=False,
    )
    return result.success


def test_a_shorter_listing_does_not_replace_the_stored_one(
    lake: FileLake, monkeypatch: pytest.MonkeyPatch
):
    def load(*nums: int) -> bool:
        monkeypatch.setattr(
            module,
            "fetch_inquiries",
            lambda _client, _kind, term: pl.DataFrame({"num": nums, "term": term}),
        )
        return materialize(lake, module.interpellations)

    with lake.connect() as con:
        # Another term's inquiries don't count.
        con.execute(
            "INSERT INTO raw.interpellations (num, term, _dagster_partition_key) "
            "SELECT range, 9, '9' FROM range(10)"
        )
    assert load(1, 2)
    assert load(1, 2, 3)
    assert not load(1, 2)
    with lake.connect() as con:
        rows = con.execute(
            "SELECT num FROM raw.interpellations WHERE term = 10 ORDER BY num"
        ).fetchall()
    assert rows == [(1,), (2,), (3,)]


def test_only_missing_bodies_are_fetched(
    lake: FileLake, monkeypatch: pytest.MonkeyPatch
):
    with lake.connect() as con:
        # 1 is stored (as an interpellation only), 3 has no text in the API yet
        con.execute(
            "INSERT INTO raw.interpellations (num, term, links) VALUES "
            "(1, 10, $body), (2, 10, $body), (3, 10, '[]'), (4, 9, $body)",
            {"body": BODY},
        )
        con.execute(
            "INSERT INTO raw.written_questions (num, term, links) VALUES (1, 10, $body)",
            {"body": BODY},
        )
        con.execute(
            "INSERT INTO raw.inquiry_bodies VALUES "
            "('interpellation', 10, 1, 'stored', now(), '10')"
        )
    monkeypatch.setattr(
        module,
        "fetch_inquiry_bodies",
        lambda _client, kind, term, nums, on_progress: pl.DataFrame(
            [(INQUIRY_CODES[kind], term, num, "fetched") for num in nums],
            schema=["kind", "term", "num", "body_html"],
            orient="row",
        ),
    )
    assert materialize(lake, module.inquiry_bodies)
    with lake.connect() as con:
        rows = con.execute(
            "SELECT kind, term, num, body_html FROM raw.inquiry_bodies ORDER BY kind, num"
        ).fetchall()
    assert rows == [
        ("interpellation", 10, 1, "stored"),
        ("interpellation", 10, 2, "fetched"),
        ("written_question", 10, 1, "fetched"),
    ]
