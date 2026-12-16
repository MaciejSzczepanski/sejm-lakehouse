import polars as pl
import pytest

from utils.polars_schema import from_json

SCHEMA = pl.Schema({"day": pl.Date, "parts": pl.List(pl.Struct({"day": pl.Date}))})


def test_nested_date_is_parsed():
    record = {"day": "2026-01-02", "parts": [{"day": "2026-01-03"}, {"day": None}]}
    df = from_json([record], SCHEMA)
    assert df.schema["parts"] == pl.List(pl.Struct({"day": pl.Date}))
    days = [part["day"] for part in df["parts"].to_list()[0]]
    assert [str(day) for day in days] == ["2026-01-03", "None"]


def test_nested_date_that_does_not_exist_is_an_error():
    with pytest.raises(pl.exceptions.PolarsError):
        from_json([{"parts": [{"day": "2026-02-30"}]}], SCHEMA)
