"""Wait until no Dagster run is in progress. `make deploy` feeds this file to Python in the
dagster-daemon container, after the new images are built and before the stack is recreated.

DefaultRunLauncher runs every run as a subprocess of the code server, so recreating the code
server kills them, and this launcher has no run monitoring to notice: a killed run stays
STARTED for good and keeps its pool slot (sejm_api, dbt), which blocks the runs after it.
Queued runs live in Postgres and survive.

The gap: a run that starts in the seconds between this check and the recreate still dies, and
has to be terminated in the UI (Terminate, then force).
"""

import sys
import time

from dagster import DagsterInstance, DagsterRunStatus, RunsFilter

IN_PROGRESS = [
    DagsterRunStatus.STARTING,
    DagsterRunStatus.STARTED,
    DagsterRunStatus.CANCELING,
]
POLL_SECONDS = 30
TIMEOUT_SECONDS = 60 * 60

instance = DagsterInstance.get()
deadline = time.monotonic() + TIMEOUT_SECONDS
while (count := instance.get_runs_count(RunsFilter(statuses=IN_PROGRESS))) > 0:
    if time.monotonic() > deadline:
        sys.exit(
            f"{count} run(s) still in progress after {TIMEOUT_SECONDS // 60} min, not deploying. "
            "A run an earlier restart killed stays STARTED until it is terminated in the UI."
        )
    print(f"waiting for {count} Dagster run(s) in progress", flush=True)
    time.sleep(POLL_SECONDS)
