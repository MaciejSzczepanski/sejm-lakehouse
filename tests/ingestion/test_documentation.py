import copy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from sejm.ingestion.documentation import compare, describe, latest_before, save

BILLS, MP = "/sejm/term{term}/bills", "/sejm/term{term}/MP"


def ref(name: str) -> dict[str, Any]:
    return {"$ref": f"#/components/schemas/{name}"}


def operation(answer: dict[str, Any], *parameters: dict[str, Any]) -> dict[str, Any]:
    content = {"application/json": {"schema": {"type": "array", "items": answer}}}
    return {
        "get": {"parameters": [*parameters], "responses": {"200": {"content": content}}}
    }


LIMIT = {"name": "limit", "schema": {"type": "integer", "maximum": 5000}}
DOCUMENTATION: dict[str, Any] = {
    "paths": {BILLS: operation(ref("Bill"), LIMIT), MP: operation(ref("MP"))},
    "components": {
        "schemas": {
            "MP": {"properties": {"club": {"type": "string"}}},
            "Bill": {
                "properties": {
                    "number": {"type": "string", "description": "of the bill"},
                    "withdrawnDate": {"type": "string", "format": "date"},
                    "status": {"type": "string", "allOf": [ref("BillStatus")]},
                    "stages": {"type": "array", "items": ref("Stage")},
                }
            },
            "BillStatus": {"type": "string", "enum": ["ACTIVE", "WITHDRAWN"]},
            # Contains itself, and nothing refers to its variant.
            "Stage": {
                "properties": {"children": {"type": "array", "items": ref("Stage")}}
            },
            "StageVoting": {"properties": {"yes": {"type": "integer"}}},
        }
    },
}


def test_description_by_endpoint():
    assert describe(DOCUMENTATION) == {
        BILLS: {
            "?limit": "integer up to 5000",
            "Bill.number": "string",
            "Bill.withdrawnDate": "string date",
            "Bill.status": "BillStatus",
            "Bill.stages": "list of Stage",
            "BillStatus": "one of ACTIVE, WITHDRAWN",
            "Stage.children": "list of Stage",
            "StageVoting.yes": "integer",
        },
        MP: {"MP.club": "string"},
    }


def test_changes_name_the_endpoint():
    now = copy.deepcopy(DOCUMENTATION)
    now["paths"][BILLS]["get"]["parameters"][0]["schema"]["maximum"] = 100
    now["paths"]["/sejm/term"] = now["paths"].pop(MP)
    schemas = now["components"]["schemas"]
    schemas["Bill"]["properties"]["title"] = {"type": "string"}
    schemas["Bill"]["properties"]["number"]["description"] = "only the prose"
    del schemas["Bill"]["properties"]["withdrawnDate"]
    schemas["BillStatus"]["enum"].append("OBSOLETE")
    schemas["StageVoting"]["properties"]["yes"] = {"type": "string"}

    assert compare(DOCUMENTATION, now) == {
        "/sejm/term": ["new endpoint"],
        MP: ["endpoint gone"],
        BILLS: [
            "?limit: integer up to 5000 -> integer up to 100",
            "Bill.title: new (string)",
            "Bill.withdrawnDate: gone (was string date)",
            "BillStatus: one of ACTIVE, WITHDRAWN -> one of ACTIVE, WITHDRAWN, OBSOLETE",
            "StageVoting.yes: integer -> string",
        ],
    }
    assert compare(DOCUMENTATION, DOCUMENTATION) == {}


def test_last_copy_before_a_day(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("LANDING_PATH", str(tmp_path))
    assert latest_before(date(2026, 1, 5)) is None
    for day in (2, 3, 5):
        save({"day": day}, date(2026, 1, day))
    # The 4th was missed; today's own copy doesn't count.
    assert latest_before(date(2026, 1, 5)) == ("2026-01-03", {"day": 3})
