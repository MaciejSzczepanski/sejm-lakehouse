# TODO

## Utrzymanie i czyszczenie DuckLake

Katalog `data/ducklake/` rośnie przez zachowywane snapshoty (szczególnie po przebudowach `dbt` tworzących `*_dbt_tmp`) oraz liczne drobne pliki Parquet z partycji dziennych (np. `derived/statement_*`). Szczegóły operacji w [docs/ducklake.md](docs/ducklake.md).

- [ ] Sprawdzić aktualne ustawienia retencji i progi katalogu (`FROM ducklake_options('lake');`) oraz rozmiar tabel/fragmentację (`ducklake_table_info('lake')`).
- [ ] Wykonać jednorazowe czyszczenie i kompakcję przez `make lake-sql`:
  - [ ] `CALL ducklake_merge_adjacent_files('lake');` (scalenie drobnych plików w `derived/statement_*`, `raw/voting_day` itd.)
  - [ ] `CALL ducklake_rewrite_data_files('lake', ...);` (przepisanie plików z nagromadzonymi delete files po `replace` / `delete+insert`)
  - [ ] `CALL ducklake_expire_snapshots('lake', older_than => now() - INTERVAL '14 days');` (dobrać docelową retencję)
  - [ ] `CALL ducklake_cleanup_old_files('lake', older_than => now() - INTERVAL '1 day', dry_run => true);` a następnie bez `dry_run`
- [ ] Zautomatyzować utrzymanie: dodać job + harmonogram w Dagsterze (np. nocny lub tygodniowy `ducklake_maintenance_job`), który uruchamia `CHECKPOINT;` lub sekwencję `merge_adjacent_files` / `rewrite_data_files` / `expire_snapshots` / `cleanup_old_files`.
- [ ] Dodać cel w `Makefile` (np. `make lake-cleanup` / `make lake-stats`) do szybkiego podglądu fragmentacji i ręcznego sprzątania.


## Optymalizacja zaciągania raw__process_details - skorzystanie z flagi lastModified/changeDate


## append zamiast upsert i deduplikacja