# Sejm lakehouse

A data platform for the open data of the Polish Sejm, the lower house of parliament. Every
morning it loads the Sejm API, models the data in dbt and refreshes a public dashboard.

**[Live dashboard](https://TODO-dashboard-url)** · **[Analyses](#analyses)**

Python · Polars · Dagster · dbt · DuckDB + DuckLake · Postgres · Streamlit · Docker · GitHub Actions

**At a glance:** 34 Dagster assets, 73 dbt models (6 dimensions, 10 facts, 13 marts), 570+ dbt
tests and an 8-page read-only dashboard.

**The current term alone (2023–2027), three quarters through as of December 2026:** 2.6 million
votes of deputies, 540,000 speaker turns in committees, 130,000 interjections and 26,000 inquiries.

<img src="docs/dashboard.png" width="800" alt="Dashboard page Interjections: which club interrupts which, against what the clubs' activity would suggest">

## How it works

```mermaid
flowchart LR
    api[Sejm API] --> raw
    subgraph lake ["DuckLake: Parquet files, catalog in Postgres"]
        raw["raw<br>as loaded"] --> derived["derived<br>parsed HTML, OCR, duplicates"]
        raw & derived --> staging --> star["star schema<br>dim_ and fct_"] --> marts["marts<br>obt_ and agg_"]
    end
    marts --> app[Streamlit dashboard]
    marts --> nb[notebooks]
```

Dagster loads `raw` and `derived` with Python and Polars, then runs dbt for the rest. The
dashboard covers votes and club discipline, the legislative process, inquiries, speeches and
committee meetings. `make dbt-serve` shows the full lineage.

## Highlights

- **Idempotent, partitioned assets.** Partitions by term, day and sitting day; every write is
  one transaction, so a failed load changes nothing ([IO manager](orchestration/resources.py)).
  `replace` swaps a partition the API can serve again. `append` keeps history: daily snapshots
  the API cannot give again, logs of fetch attempts, texts fetched once. Staging takes the
  latest version, so a rerun gives the same result.
- **Late-arriving data.** Transcripts and committee records appear days or weeks after a
  sitting. A daily check compares counts with the API and reloads what changed; missing
  records are retried for 60 days ([sensors](orchestration/sensors.py)).
- **Defensive loads.** An empty load, or a list shorter than the stored one, fails. The API
  documentation is compared day by day to catch schema changes. One request per second (the
  API's limit), with retries.
- **Incremental only where it pays.** At this size most models are rebuilt in full on every
  run, so nothing goes stale. Votes are the exception: 3 models, the largest a party-discipline
  mart of over 60 million rows over two terms, process only new or reloaded sitting days with
  `delete+insert`, not by a high-water mark ([why](transform/macros/unprocessed_sitting_days.sql)).
- **Dimensional model.** A star schema, with bills as an accumulating snapshot fact
  ([fct_sejm__bills](transform/models/intermediate/sejm/facts/fct_sejm__bills.sql)). The
  dashboard reads one-big-table and aggregate marts.
- **History the API does not keep.** The API has only today's deputies and clubs, so the
  pipeline takes a daily snapshot. From these come SCD2-style club membership periods
  (`valid_from`, `valid_to`), with gaps filled from the votes, joined to the facts
  point-in-time ([periods](transform/models/intermediate/sejm/int_sejm__deputy_club_periods.sql)).
- **Data quality and monitoring.** dbt tests run as Dagster asset checks after each build: keys,
  relationships, accepted values and domain rules. A stage name new to the API fails a
  [test](transform/tests/assert_process_stages_mapped.sql), and so does committee membership
  that disagrees with the stenographers' labels for over 1% of speakers
  ([test](transform/tests/assert_committee_outside_label_matches_membership.sql)).
- **Python where SQL is not enough.** Parsing transcript HTML, OCR of scanned PDFs, and
  finding near-duplicate inquiries ([method](docs/inquiry_duplicates.md)).
- **CI/CD.** Lint (ruff, sqlfluff), pytest and a load of the Dagster and dbt definitions on
  every pull request; a green main deploys to a VPS ([workflow](.github/workflows/ci.yml)).

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| DuckLake, not Postgres or a DuckDB file | DuckDB is columnar and fast for analytics. DuckLake lets many processes write while the dashboard reads, and adds snapshots | No primary keys: the loader and dbt tests keep keys unique. Time travel is kept for 7 days |
| Open storage: Parquet files, catalog in Postgres | Storage and compute are separate: data grows as files, and each reader runs its own DuckDB. The files can move to S3 or GCS and the catalog to a managed Postgres, with no vendor lock-in | A young format: a catalog bug in one release forced an upgrade |
| Inquiry texts fetched once, apart from the list | A published text does not change, the list (status, answers) does. Fetching all 26,000 texts again would take over 7 hours a day | A text the Sejm corrects later stays as first loaded |
| Daily snapshots of deputies and clubs | The API has no history | A missed day is a gap that cannot be filled later |
| One dbt build after all loads | Facts join several sources, so a build per partition would repeat the work | New data shows up only once every load has finished |

## Analyses

- [How long is a minute in the Sejm?](analyses/how_long_is_a_sejm_minute.ipynb) A one-minute
  question takes about 70 seconds, whoever leads the debate. A strict chair saves a few
  seconds at most.
- [Do ministers answer their own side faster?](analyses/do_ministers_answer_their_own_side_faster.ipynb)
  Compared with the same minister in the same month, the opposition waits over the 21-day
  limit more often, by 4.8 percentage points, and the gap grows during the term.

## Repository

```
orchestration/   Dagster: assets, jobs, schedules, sensors
src/sejm/        loading and parsing, independent of Dagster
transform/       dbt: staging, star schema, marts
app/             Streamlit dashboard
analyses/        notebooks
tests/           pytest, no network or database
```

## Run it locally

Needs Docker and make, plus [uv](https://docs.astral.sh/uv/) for the host tools.

```bash
cp .env.example .env.dev   # set the passwords; make says if anything else is missing
make up                    # Postgres, Dagster on localhost:3000, dashboard on localhost:8502
make help                  # every other command
```

Turn on the schedules in Dagster, or start a job by hand. For tests and lint on the host:
`uv sync --all-groups`, then `make test lint`.
