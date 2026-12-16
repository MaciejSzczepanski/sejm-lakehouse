import dagster as dg
from dagster_dbt import DbtCliResource

from orchestration.assets.dbt_assets import sejm_dbt_models, sejm_dbt_project
from orchestration.assets.sejm import derived as sejm_derived
from orchestration.assets.sejm import raw as sejm_raw
from orchestration.assets.sejm.raw.api_documentation import (
    api_documentation_job,
    daily_api_documentation_schedule,
)
from orchestration.assets.sejm.raw.inquiry import (
    daily_interpellations_check_sensor,
    daily_written_questions_check_sensor,
    interpellations_job,
    written_questions_job,
)
from orchestration.assets.sejm.raw.snapshots import (
    daily_snapshots_schedule,
    snapshots_job,
)
from orchestration.assets.sejm.raw.term_end import term_end_job
from orchestration.assets.sejm.raw.votings import (
    daily_voting_check_schedule,
    voting_job,
)
from orchestration.resources import (
    SEJM_API_POOL,
    DuckLakeResource,
    PolarsDuckLakeIOManager,
    SejmApiResource,
)


def _check_sejm_api_pool(assets: list) -> None:
    """Every asset that uses the sejm_api resource must be in SEJM_API_POOL - otherwise it
    bypasses the limit on concurrent API calls (see dagster_home/dagster.yaml)."""
    missing = [
        a.op.name
        for a in assets
        if isinstance(a, dg.AssetsDefinition)
        and "sejm_api" in a.required_resource_keys
        and a.op.pool != SEJM_API_POOL
    ]
    if missing:
        raise dg.DagsterInvariantViolationError(
            f"assets using sejm_api without pool={SEJM_API_POOL!r}: {', '.join(missing)}"
        )


lake = DuckLakeResource()

assets = [
    *dg.load_assets_from_package_module(sejm_raw),
    *dg.load_assets_from_package_module(sejm_derived),
    sejm_dbt_models,
]
_check_sejm_api_pool(assets)

defs = dg.Definitions(
    assets=assets,
    jobs=[
        interpellations_job,
        written_questions_job,
        voting_job,
        snapshots_job,
        term_end_job,
        api_documentation_job,
    ],
    sensors=[
        daily_interpellations_check_sensor,
        daily_written_questions_check_sensor,
    ],
    schedules=[
        daily_voting_check_schedule,
        daily_snapshots_schedule,
        daily_api_documentation_schedule,
    ],
    resources={
        "lake": lake,
        "lake_io_manager": PolarsDuckLakeIOManager(lake=lake),
        "sejm_api": SejmApiResource(),
        "dbt": DbtCliResource(project_dir=sejm_dbt_project),
    },
)
