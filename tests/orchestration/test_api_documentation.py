import copy
import json
from datetime import date
from pathlib import Path

import dagster as dg
import pytest

from orchestration.assets.sejm.raw import api_documentation as module
from orchestration.resources import SejmApiResource
from tests.ingestion.test_documentation import BILLS, DOCUMENTATION


def test_change_of_the_documentation_is_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("LANDING_PATH", str(tmp_path))
    now = copy.deepcopy(DOCUMENTATION)
    monkeypatch.setattr(module, "fetch_documentation", lambda _: now)

    def check() -> dg.AssetCheckEvaluation:
        result = dg.materialize(
            [module.api_documentation], resources={"sejm_api": SejmApiResource()}
        )
        (evaluation,) = result.get_asset_check_evaluations()
        return evaluation

    assert check().passed, "nothing to compare the first copy with"
    (copy_of_today,) = tmp_path.rglob("*.json")
    assert json.loads(copy_of_today.read_text()) == DOCUMENTATION

    copy_of_today.rename(copy_of_today.with_name(f"{date(2026, 1, 2)}.json"))
    assert check().passed

    now["components"]["schemas"]["BillStatus"]["enum"].append("OBSOLETE")
    evaluation = check()
    assert not evaluation.passed
    assert evaluation.severity == dg.AssetCheckSeverity.WARN
    assert evaluation.description is not None
    assert evaluation.description.splitlines()[0] == BILLS
