# sejm-lakehouse

## Working here

- Check changes with `make test` and `make lint`; CI (`.github/workflows/ci.yml`) runs both and
  loads the Dagster definitions. Run dbt through make, with a selection:
  `make dbt ARGS="build -s stg_sejm__prints+"`.
- Query the lake with `echo "from marts.obt_sejm__inquiry limit 5;" | make -s lake-sql`.
- The local stack is the development one (`APP_ENV=dev`: `.env.dev`, `docker-compose.dev.yml`).
  Host commands write to the same lake as the containers, and the code is mounted into them, so
  even an uncommitted edit reaches the next run.
- Production runs on a server (`APP_ENV=prod`) with the code baked into the images and no host
  tools: dbt runs there only through Dagster. Every push to main that passes CI is deployed
  there (`make deploy`, after Dagster's runs in progress finish).
- `make dbt` bypasses Dagster's `dbt` pool: check that no build is running first.
- After changing the logic of an incremental model, rebuild it and what follows it with
  `--full-refresh`; otherwise the old rows stay, without an error. In prod: materialize them in
  Dagster with the run config `full_refresh: true`, and say so in the commit body.

## Style

- Prefer the simple solution; name the gap it leaves in a sentence instead of covering every case.
- Code, comments, docs, commits and the app's interface in English.
- Text from the Sejm (titles, names, process stages, quotes) stays in Polish as published: never
  translate or map it. Values the project defines are English codes; the app gives them labels.
- Comments say why, not what.
- Commit subject: lowercase, no prefix. Body: why, and what has to be run afterwards.
