"""dbt models from transform/ as Dagster assets.

Source tables keep dagster-dbt's default key, [source name, table name], which is exactly the
key of the ingestion asset that writes them (raw/prints, intermediate/inquiry_duplicates), so
every model is wired downstream of the Python assets. Models are keyed [schema, model name]
to match that convention (staging/stg_sejm__prints).

The manifest is read at import time. In the code-server container DBT_TARGET_PATH points at
container-local storage, the first load parses the project, and `make dbt-reload` re-parses it
after models change. On the host, `dagster dev` re-parses on every load (prepare_if_dev).
"""

import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import dagster as dg
from dagster_dbt import (
    DagsterDbtTranslator,
    DbtCliResource,
    DbtProject,
    dbt_assets,
)

DBT_PROJECT_DIR = Path(__file__).resolve().parents[2] / "transform"

sejm_dbt_project = DbtProject(
    project_dir=DBT_PROJECT_DIR,
    profiles_dir=DBT_PROJECT_DIR,
    target_path=os.environ.get("DBT_TARGET_PATH", "target"),
)
sejm_dbt_project.prepare_if_dev()
if not sejm_dbt_project.manifest_path.exists():
    # Only the code server's first load gets here; run workers it spawns afterwards find the
    # manifest and skip it, so concurrent runs never parse into the same target dir at once.
    sejm_dbt_project.preparer.prepare(sejm_dbt_project)


class SejmDbtTranslator(DagsterDbtTranslator):
    def get_asset_key(self, dbt_resource_props: Mapping[str, Any]) -> dg.AssetKey:
        if dbt_resource_props["resource_type"] in ("model", "seed", "snapshot"):
            return dg.AssetKey(
                [dbt_resource_props["schema"], dbt_resource_props["name"]]
            )
        return super().get_asset_key(dbt_resource_props)

    def get_group_name(self, dbt_resource_props: Mapping[str, Any]) -> str:
        return "sejm"


@dbt_assets(
    manifest=sejm_dbt_project.manifest_path,
    project=sejm_dbt_project,
    dagster_dbt_translator=SejmDbtTranslator(),
)
def sejm_dbt_models(context: dg.AssetExecutionContext, dbt: DbtCliResource):
    yield from dbt.cli(["build"], context=context).stream()
