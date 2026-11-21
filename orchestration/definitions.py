import dagster as dg
from dagster_dbt import DbtCliResource

from orchestration.assets.dbt_assets import sejm_dbt_models, sejm_dbt_project
from orchestration.assets.sejm import intermediate as sejm_intermediate
from orchestration.assets.sejm import raw as sejm_raw
from orchestration.assets.sejm.raw.inquiry import (
    daily_interpellations_check_sensor,
    daily_written_questions_check_sensor,
    interpellations_job,
    written_questions_job,
)
from orchestration.assets.sejm.raw.votings import (
    daily_voting_check_schedule,
    voting_job,
)
from orchestration.resources import (
    PolarsPostgresIOManager,
    PostgresResource,
    SejmApiResource,
)
from utils.db import build_database_url

postgres = PostgresResource(
    connection_string=build_database_url("WAREHOUSE_PG")
)

defs = dg.Definitions(
    assets=[
        *dg.load_assets_from_package_module(sejm_raw),
        *dg.load_assets_from_package_module(sejm_intermediate),
        sejm_dbt_models,
    ],
    jobs=[
        interpellations_job,
        written_questions_job,
        voting_job,
    ],
    sensors=[
        daily_interpellations_check_sensor,
        daily_written_questions_check_sensor,
    ],
    schedules=[daily_voting_check_schedule],
    resources={
        "postgres": postgres,
        "postgres_io_manager": PolarsPostgresIOManager(postgres=postgres),
        "sejm_api": SejmApiResource(),
        "dbt": DbtCliResource(project_dir=sejm_dbt_project),
    },
)
