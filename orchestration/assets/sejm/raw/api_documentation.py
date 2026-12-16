"""The API's documentation, taken once a day and compared with the copy from the day before.

A change shows up as a warning of the check `unchanged`, which names the endpoints.
"""

from datetime import datetime

import dagster as dg

from orchestration.resources import SEJM_API_POOL, SejmApiResource
from sejm.ingestion.config import WARSAW_TZ
from sejm.ingestion.documentation import (
    compare,
    fetch_documentation,
    latest_before,
    save,
)

KEY = dg.AssetKey(["raw", "api_documentation"])


@dg.asset(
    key=KEY,
    kinds={"python"},
    group_name="sejm",
    pool=SEJM_API_POOL,
    check_specs=[dg.AssetCheckSpec("unchanged", asset=KEY)],
)
def api_documentation(sejm_api: SejmApiResource) -> dg.MaterializeResult:
    today = datetime.now(tz=WARSAW_TZ).date()
    documentation = fetch_documentation(sejm_api.client)
    day, before = latest_before(today) or ("", documentation)
    changes = compare(before, documentation)
    report = "\n\n".join("\n  ".join([path, *lines]) for path, lines in changes.items())
    save(documentation, today)
    return dg.MaterializeResult(
        metadata={"compared_with": day or "nothing, the first copy"},
        check_results=[
            dg.AssetCheckResult(
                check_name="unchanged",
                passed=not changes,
                severity=dg.AssetCheckSeverity.WARN,
                description=report,
            )
        ],
    )


api_documentation_job = dg.define_asset_job(
    name="api_documentation_check",
    selection=dg.AssetSelection.assets(api_documentation),
)

daily_api_documentation_schedule = dg.ScheduleDefinition(
    name="daily_api_documentation_schedule",
    job=api_documentation_job,
    cron_schedule="37 5 * * *",
    execution_timezone="Europe/Warsaw",
)
