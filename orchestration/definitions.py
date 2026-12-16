import dagster as dg
from dagster_dbt import DbtCliResource

from orchestration.assets.dbt_assets import sejm_dbt_models, sejm_dbt_project
from orchestration.assets.lake_cleanup import lake_cleanup
from orchestration.assets.sejm import derived as sejm_derived
from orchestration.assets.sejm import raw as sejm_raw
from orchestration.jobs import assets_of, jobs
from orchestration.resources import (
    SEJM_API_POOL,
    DuckLakeResource,
    PolarsDuckLakeIOManager,
    SejmApiResource,
)
from orchestration.schedules import schedules
from orchestration.sensors import sensors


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


def _check_every_asset_has_a_job(assets: list) -> None:
    """An asset in a group no job selects would only ever be materialized by hand."""
    missing = (dg.AssetSelection.all() - assets_of(jobs)).resolve(assets)
    if missing:
        names = ", ".join(sorted(key.to_user_string() for key in missing))
        raise dg.DagsterInvariantViolationError(
            f"assets in no job: {names} - set their group_name to a group of jobs.py"
        )


lake = DuckLakeResource()

assets = [
    *dg.load_assets_from_package_module(sejm_raw),
    *dg.load_assets_from_package_module(sejm_derived),
    sejm_dbt_models,
    lake_cleanup,
]
_check_sejm_api_pool(assets)
_check_every_asset_has_a_job(assets)

defs = dg.Definitions(
    assets=assets,
    jobs=jobs,
    sensors=sensors,
    schedules=schedules,
    resources={
        "lake": lake,
        "lake_io_manager": PolarsDuckLakeIOManager(lake=lake),
        "sejm_api": SejmApiResource(),
        "dbt": DbtCliResource(project_dir=sejm_dbt_project),
    },
)
