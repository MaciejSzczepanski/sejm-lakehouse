import dagster as dg

from orchestration.assets.sejm import raw as sejm_raw
from orchestration.assets.sejm.raw.inquiry import (
    daily_interpellations_check_sensor,
    daily_written_questions_check_sensor,
    interpellations_job,
    seed_inquiry_partitions_job,
    written_questions_job,
)
from orchestration.resources import (
    PolarsPostgresIOManager,
    PostgresResource,
    SejmApiResource,
)
from utils.db import build_database_url

postgres = PostgresResource(connection_string=build_database_url("WAREHOUSE_PG"))

defs = dg.Definitions(
    assets=dg.load_assets_from_package_module(sejm_raw),
    jobs=[interpellations_job, written_questions_job, seed_inquiry_partitions_job],
    sensors=[daily_interpellations_check_sensor, daily_written_questions_check_sensor],
    resources={
        "postgres": postgres,
        "postgres_io_manager": PolarsPostgresIOManager(postgres=postgres),
        "sejm_api": SejmApiResource(),
    },
)
