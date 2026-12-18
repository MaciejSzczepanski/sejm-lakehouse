"""dbt models from transform/ as Dagster assets.

Source tables keep dagster-dbt's default key, [source name, table name], which is exactly the
key of the ingestion asset that writes them (raw/prints, derived/inquiry_duplicates), so
every model is wired downstream of the Python assets. Models are keyed [schema, model name]
to match that convention (staging/stg_sejm__prints).

The manifest is read at import time. In the code-server container DBT_TARGET_PATH points at
container-local storage, the first load parses the project, and `make dbt-reload` re-parses it
after models change. With DBT_PARSE_ON_LOAD=1 (dev) every load of the code location re-parses,
so "Reload definitions" in the UI is enough. On the host, `dagster dev` re-parses on every load
(prepare_if_dev).
"""

import os
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import dagster as dg
from dagster._utils import run_with_concurrent_update_guard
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


def _is_code_location_load() -> bool:
    """True in the process that loads the code location (`dagster api grpc`, restarted on
    every "Reload definitions"), False in run and step workers (`dagster api execute_*`),
    which import this module too and must not re-parse on every run. Under `dagster dev`
    prepare_if_dev has already parsed."""
    return sys.argv[1:3] == ["api", "grpc"] and not os.environ.get("DAGSTER_IS_DEV_CLI")


def _reparse_manifest(project: DbtProject) -> None:
    """Parse into a side target dir and swap manifest.json in with os.replace, so a run
    worker reading the manifest at import never sees a half-written file. The side dir is
    kept between loads, so its partial_parse.msgpack makes the next parse incremental."""
    side_target = project.manifest_path.parent / "reparse"
    DbtCliResource(project_dir=project).cli(
        ["parse", "--quiet"], target_path=side_target
    ).wait()
    os.replace(side_target / "manifest.json", project.manifest_path)


sejm_dbt_project.prepare_if_dev()
if not sejm_dbt_project.manifest_path.exists():
    # Only the code server's first load gets here; run workers it spawns afterwards find the
    # manifest and skip it, so concurrent runs never parse into the same target dir at once.
    # This also runs dbt deps; after a packages.yml change use `make dbt-reload`.
    sejm_dbt_project.preparer.prepare(sejm_dbt_project)
elif os.environ.get("DBT_PARSE_ON_LOAD") == "1" and _is_code_location_load():
    # The lock serialises an old and a new code location process overlapping on reload.
    run_with_concurrent_update_guard(
        sejm_dbt_project.manifest_path, _reparse_manifest, project=sejm_dbt_project
    )


class SejmDbtTranslator(DagsterDbtTranslator):
    def get_asset_key(self, dbt_resource_props: Mapping[str, Any]) -> dg.AssetKey:
        if dbt_resource_props["resource_type"] in ("model", "seed", "snapshot"):
            return dg.AssetKey(
                [dbt_resource_props["schema"], dbt_resource_props["name"]]
            )
        return super().get_asset_key(dbt_resource_props)

    def get_group_name(self, dbt_resource_props: Mapping[str, Any]) -> str:
        # Every model and seed has one of the schemas of dbt_project.yml; the dbt job in
        # jobs.py selects them.
        return dbt_resource_props["schema"]


class DbtBuildConfig(dg.Config):
    """After the logic of an incremental model changes, materialize it and what follows it
    with full_refresh: true - an ordinary build keeps the old rows. Through Dagster, unlike
    `make dbt --full-refresh`, it waits for the dbt pool and works where the host has no dbt."""

    full_refresh: bool = False


@dbt_assets(
    manifest=sejm_dbt_project.manifest_path,
    project=sejm_dbt_project,
    dagster_dbt_translator=SejmDbtTranslator(),
    # One build at a time (dagster.yaml > concurrency): two would write the same tables.
    pool="dbt",
)
def sejm_dbt_models(
    context: dg.AssetExecutionContext, dbt: DbtCliResource, config: DbtBuildConfig
):
    args = ["build", "--full-refresh"] if config.full_refresh else ["build"]
    yield from dbt.cli(args, context=context).stream()
