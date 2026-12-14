# Przewodnik po DuckLake

Krótka ściągawka z poruszania się po hurtowni DuckLake w tym projekcie: podgląd tabel i widoków, historia snapshotów, time travel, diffy wierszy, zmiany schematu, pliki Parquet oraz utrzymanie katalogu.

## Jak się połączyć

Dane leżą jako pliki Parquet w `data/ducklake/`, a katalog metadanych w bazie `ducklake` w Postgresie. Katalog jest podpinany pod aliasem `lake` i ustawiany jako domyślny (`USE lake`), więc zamiast `lake.raw.deputies` wystarczy `raw.deputies`.

```bash
make lake-sql                 # interaktywne CLI DuckDB z podpiętym katalogiem `lake`
make psql DB=ducklake         # bezpośredni dostęp do tabel metadanych w Postgresie
```

Z Pythona (notebook, skrypt):

```python
from utils.db import connect_lake   # wymaga zmiennych DUCKLAKE_* (np. uv run --env-file .env.dev)

con = connect_lake()
con.sql("FROM ducklake_snapshots('lake') ORDER BY snapshot_id DESC LIMIT 10").show()
```

> Wszystkie tabele metadanych katalogu (`ducklake_snapshot`, `ducklake_table`, `ducklake_column` itd.) są widoczne bezpośrednio w `make lake-sql` pod prefiksem `__ducklake_metadata_lake.<tabela>`. Nie trzeba więc przełączać się na `psql`, żeby robić na nich zapytania SQL — traktuj je wyłącznie jako tabele tylko do odczytu.

## Schematy, tabele i widoki

Warstwy hurtowni:

| schemat | typ obiektów | właściciel |
|---|---|---|
| `raw` | tabele | migracje lake + assety Pythonowe (Dagster) |
| `derived` | tabele | migracje lake + assety Pythonowe (Dagster) |
| `staging` | widoki | dbt (`transform/models/staging/`) |
| `int` | widoki i tabele incremental | dbt (`transform/models/intermediate/`) |
| `marts` | tabele (część incremental) | dbt (`transform/models/marts/`) |
| `meta` | tabela `schema_migrations` | mechanizm migracji (`sejm.lake.migrate`) |

Podstawowe polecenia w `make lake-sql`:

```sql
SHOW ALL TABLES;                         -- wszystkie tabele i widoki ze wszystkimi kolumnami
SHOW TABLES FROM raw;                    -- lista tabel w schemacie
DESCRIBE raw.deputies;                   -- kolumny i typy tabeli
SUMMARIZE raw.deputies;                  -- szybki profil (min, max, null%, distinct)

-- Przegląd wszystkich obiektów z podziałem na tabele i widoki
SELECT table_schema, table_name, table_type
FROM information_schema.tables
WHERE table_catalog = 'lake'
ORDER BY table_schema, table_type, table_name;
```

## Snapshoty i historia zmian

Każdy commit w DuckLake (materializacja assetu w Dagsterze, uruchomienie dbt, migracja) tworzy nowy, rosnący `snapshot_id`. Numer `schema_version` rośnie tylko wtedy, gdy zmienił się schemat (DDL).

```sql
-- Bieżący snapshot
FROM lake.current_snapshot();

-- Ostatnie 20 snapshotów
SELECT snapshot_id, snapshot_time, schema_version, changes, author, commit_message
FROM ducklake_snapshots('lake')
ORDER BY snapshot_id DESC
LIMIT 20;
```

Kolumna `changes` podsumowuje, co zdarzyło się w danym snapshocie (np. `tables_inserted_into`, `tables_deleted_from`, `tables_created`, `tables_altered`, `schemas_created`).

## Wersje konkretnej tabeli i time travel

### Które snapshoty zmieniły wybraną tabelę

Najpewniejsze źródło to katalog metadanych (`__ducklake_metadata_lake`), bo potrafi pokazać zarówno operacje na danych (`ducklake_data_file`, `ducklake_delete_file`), jak i DDL na samej tabeli (`ducklake_table`):

```sql
WITH target AS (
    SELECT t.table_id, t.begin_snapshot, t.end_snapshot
    FROM __ducklake_metadata_lake.ducklake_table AS t
    JOIN __ducklake_metadata_lake.ducklake_schema AS s USING (schema_id)
    WHERE s.schema_name = 'raw'
      AND t.table_name = 'deputies'
),
events AS (
    SELECT begin_snapshot AS snapshot_id, 'table_created' AS event FROM target
    UNION ALL
    SELECT end_snapshot, 'table_dropped_or_replaced' FROM target WHERE end_snapshot IS NOT NULL
    UNION ALL
    SELECT df.begin_snapshot, 'data_added'
    FROM __ducklake_metadata_lake.ducklake_data_file AS df
    JOIN target USING (table_id)
    UNION ALL
    SELECT dl.begin_snapshot, 'rows_deleted'
    FROM __ducklake_metadata_lake.ducklake_delete_file AS dl
    JOIN target USING (table_id)
)
SELECT
    e.snapshot_id,
    sn.snapshot_time,
    sn.schema_version,
    string_agg(DISTINCT e.event, ', ' ORDER BY e.event) AS events,
    sc.changes_made
FROM events AS e
JOIN __ducklake_metadata_lake.ducklake_snapshot AS sn USING (snapshot_id)
LEFT JOIN __ducklake_metadata_lake.ducklake_snapshot_changes AS sc USING (snapshot_id)
GROUP BY e.snapshot_id, sn.snapshot_time, sn.schema_version, sc.changes_made
ORDER BY e.snapshot_id DESC;
```

> **Uwaga przy `CREATE OR REPLACE TABLE`:** modele dbt zmaterializowane jako `table` (bez incremental) przy każdym pełnym przebudowaniu tworzą nową tabelę pod tą samą nazwą. W katalogu dostaje ona nowy `table_id`, a stara wersja dostaje `end_snapshot`. Powyższe zapytanie obejmuje wszystkie `table_id` dla danej pary `(schema_name, table_name)`, więc nie gubi historii sprzed przebudowania.

### Podgląd tabeli w przeszłości (time travel)

Możesz odpytać dowolną tabelę po numerze snapshotu albo po znaczniku czasu:

```sql
-- Po numerze wersji (snapshot_id)
SELECT * FROM raw.deputies AT (VERSION => 42) LIMIT 10;

-- Po dacie i czasie
SELECT * FROM raw.deputies AT (TIMESTAMP => '2026-11-28 12:00:00+01') LIMIT 10;
```

Porównanie liczby wierszy albo różnic między dwiema wersjami:

```sql
SELECT 'v40' AS ver, count(*) AS n FROM raw.deputies AT (VERSION => 40)
UNION ALL
SELECT 'v42' AS ver, count(*) AS n FROM raw.deputies AT (VERSION => 42);

-- Wiersze dodane/zmienione między v40 a v42
SELECT * FROM raw.deputies AT (VERSION => 42)
EXCEPT
SELECT * FROM raw.deputies AT (VERSION => 40);
```

### Podgląd całego katalogu na konkretnym snapshocie

Klauzula `AT (...)` działa na pojedynczych tabelach. Jeśli chcesz odpytywać widoki (`staging`, `int`) na historycznym stanie całej hurtowni, podepnij katalog w trybie tylko do odczytu z ustalonym `SNAPSHOT_VERSION` (lub `SNAPSHOT_TIME`):

```sql
-- W sesji `make lake-sql` (sekret `ducklake_catalog` jest już utworzony)
ATTACH 'ducklake:postgres:' AS lake_old (
    META_SECRET 'ducklake_catalog',
    SNAPSHOT_VERSION 42,
    READ_ONLY
);

SELECT count(*) FROM lake_old.staging.stg_sejm__prints;
DETACH lake_old;
```

## Podgląd zmian danych między wersjami (Change Data Feed)

Zamiast ręcznego `EXCEPT` możesz użyć wbudowanych funkcji diffujących DuckLake. Zwracają one wszystkie kolumny tabeli plus trzy kolumny techniczne: `snapshot_id`, `rowid` i `change_type` (`insert`, `delete`, `update_preimage`, `update_postimage`).

```sql
-- Wszystkie zmiany między snapshotem 40 a 42 (przedział domknięty)
SELECT snapshot_id, change_type, rowid, * EXCLUDE (snapshot_id, change_type, rowid)
FROM ducklake_table_changes('lake', 'raw', 'deputies', 40, 42);

-- To samo po przedziale czasu
SELECT snapshot_id, change_type, count(*) AS n_rows
FROM ducklake_table_changes(
    'lake', 'raw', 'deputies',
    now() - INTERVAL '7 days',
    now()
)
GROUP BY 1, 2
ORDER BY 1, 2;

-- Tylko dodane albo tylko usunięte wiersze
FROM ducklake_table_insertions('lake', 'raw', 'deputies', 40, 42);
FROM ducklake_table_deletions('lake', 'raw', 'deputies', 40, 42);
```

> **Jak to wygląda w tym projekcie:** `PolarsDuckLakeIOManager` w trybie `replace` oraz modele incremental dbt (`delete+insert`) w jednej transakcji usuwają wiersze partycji i wstawiają nowe. Ponowna materializacja tej samej partycji pokaże się więc jako `delete` i `insert` w jednym `snapshot_id`. Tabele w trybie `append` mają wyłącznie `insert`: ich historia leży w samych danych (każda wersja rekordu to osobny wiersz), więc nie znika po `ducklake_expire_snapshots`.

## Zmiany schematu (schema evolution i migracje)

W tym projekcie zmiany schematu dla `raw` i `derived` śledzisz na dwóch poziomach:

### 1. Migracje aplikacji (`meta.schema_migrations`)

```bash
make db-current   # ostatnia wykonana migracja
make db-history   # lista wszystkich plików z src/sejm/lake/migrations/ (applied / pending)
```

Lub w SQL:

```sql
SELECT * FROM meta.schema_migrations ORDER BY version;
```

### 2. Historia schematu w katalogu DuckLake

#### Które snapshoty zmieniły schemat

```sql
WITH s AS (
    SELECT
        snapshot_id,
        snapshot_time,
        schema_version,
        lag(schema_version) OVER (ORDER BY snapshot_id) AS prev_schema_version,
        changes
    FROM ducklake_snapshots('lake')
)
SELECT snapshot_id, snapshot_time, schema_version, changes
FROM s
WHERE prev_schema_version IS NULL OR schema_version <> prev_schema_version
ORDER BY snapshot_id DESC;
```

#### Historia kolumn konkretnej tabeli

Tabela `ducklake_column` przechowuje każdą wersję kolumny z zakresem `[begin_snapshot, end_snapshot)`. Zmiana typu, zmiana nazwy albo usunięcie kolumny zamyka stary wiersz (`end_snapshot`) i ewentualnie otwiera nowy:

```sql
SELECT
    t.table_id,
    c.column_id,
    c.column_order,
    c.column_name,
    c.column_type,
    c.nulls_allowed,
    c.begin_snapshot,
    sb.snapshot_time AS added_at,
    c.end_snapshot,
    se.snapshot_time AS removed_or_changed_at
FROM __ducklake_metadata_lake.ducklake_column AS c
JOIN __ducklake_metadata_lake.ducklake_table AS t USING (table_id)
JOIN __ducklake_metadata_lake.ducklake_schema AS s USING (schema_id)
JOIN __ducklake_metadata_lake.ducklake_snapshot AS sb ON sb.snapshot_id = c.begin_snapshot
LEFT JOIN __ducklake_metadata_lake.ducklake_snapshot AS se ON se.snapshot_id = c.end_snapshot
WHERE s.schema_name = 'raw'
  AND t.table_name = 'deputies'
ORDER BY t.table_id, c.column_order, c.begin_snapshot;
```

Kolumny z `end_snapshot IS NULL` (przy aktywnym `t.end_snapshot IS NULL`) to bieżący schemat tabeli.

#### Porównanie schematu tabeli między dwoma snapshotami

```sql
SELECT column_name, column_type FROM (DESCRIBE SELECT * FROM raw.deputies AT (VERSION => 10))
EXCEPT
SELECT column_name, column_type FROM (DESCRIBE raw.deputies);
```

#### Historia definicji widoków (np. `staging` z dbt)

```sql
SELECT
    v.view_name,
    v.begin_snapshot,
    sb.snapshot_time AS created_at,
    v.end_snapshot,
    v.sql
FROM __ducklake_metadata_lake.ducklake_view AS v
JOIN __ducklake_metadata_lake.ducklake_schema AS s USING (schema_id)
JOIN __ducklake_metadata_lake.ducklake_snapshot AS sb ON sb.snapshot_id = v.begin_snapshot
WHERE s.schema_name = 'staging'
  AND v.view_name = 'stg_sejm__prints'
ORDER BY v.begin_snapshot DESC;
```

#### Jakie zmiany DDL nie przepisują plików Parquet

DuckLake realizuje poniższe zmiany wyłącznie w metadanych (bez przepisywania starych plików w `data/ducklake/`), a zapytania historyczne nadal widzą stary schemat:

- `ALTER TABLE ... ADD COLUMN ...`
- `ALTER TABLE ... DROP COLUMN ...`
- `ALTER TABLE ... RENAME COLUMN ... TO ...`
- bezpieczne poszerzanie typu (np. `INTEGER` -> `BIGINT`).

## Pliki Parquet, fragmentacja i opcje katalogu

### Rozmiar tabel i liczba plików

```sql
SELECT
    s.schema_name,
    ti.table_name,
    ti.file_count,
    round(ti.file_size_bytes / 1024.0 / 1024.0, 2) AS data_mb,
    ti.delete_file_count,
    round(ti.delete_file_size_bytes / 1024.0 / 1024.0, 2) AS delete_mb
FROM ducklake_table_info('lake') AS ti
JOIN __ducklake_metadata_lake.ducklake_schema AS s USING (schema_id)
ORDER BY ti.file_size_bytes DESC;
```

Na co patrzeć:
- **duże `file_count` przy małym `data_mb`** — dużo drobnych plików Parquet (częste małe dopisywanie); warto scalić pliki (`ducklake_merge_adjacent_files`),
- **rosnące `delete_file_count`** — nagromadzone pliki usunięć z operacji `DELETE`/`replace`; warto przepisać pliki danych (`ducklake_rewrite_data_files`).

### Lista plików Parquet dla konkretnej tabeli

```sql
-- Aktywne pliki w bieżącej wersji
FROM ducklake_list_files('lake', 'deputies', schema => 'raw');

-- Pliki dla wersji historycznej
FROM ducklake_list_files('lake', 'deputies', schema => 'raw', snapshot_version => 42);
```

### Ustawienia katalogu

```sql
FROM ducklake_options('lake');
```

## Utrzymanie i sprzątanie plików

Ponieważ DuckLake zachowuje stare pliki Parquet i delete files dla time travel, katalog `data/ducklake/` z czasem rośnie — zwłaszcza przy częstym przeładowywaniu partycji (`replace`) i `delete+insert` w dbt.

Operacje utrzymaniowe (uruchamiane z `make lake-sql`):

```sql
-- 1. Scalenie małych, sąsiadujących plików Parquet (cały lake albo jedna tabela)
CALL ducklake_merge_adjacent_files('lake');
CALL ducklake_merge_adjacent_files('lake', 'voting_day', schema => 'raw');

-- 2. Przepisanie plików z dużą liczbą usuniętych wierszy (domyślny próg: 0.95)
CALL ducklake_rewrite_data_files('lake', 'voting_day', schema => 'raw', delete_threshold => 0.5);

-- 3. Wygaszenie starych snapshotów (UWAGA: po tym nie zadziała time travel sprzed tej daty!)
CALL ducklake_expire_snapshots('lake', older_than => now() - INTERVAL '14 days');

-- 4. Fizyczne usunięcie nieużywanych plików Parquet z data/ducklake/
--    Najpierw podgląd na sucho:
CALL ducklake_cleanup_old_files('lake', older_than => now() - INTERVAL '1 day', dry_run => true);
--    Właściwe czyszczenie:
CALL ducklake_cleanup_old_files('lake', older_than => now() - INTERVAL '1 day');
```

Skrótem łączącym cały cykl utrzymania (flush, wygaszenie snapshotów według opcji katalogu, scalanie, przepisywanie, sprzątanie starych i osieroconych plików) jest:

```sql
CHECKPOINT;
```

Przed pierwszym użyciem `CHECKPOINT` sprawdź `FROM ducklake_options('lake');`, żeby upewnić się co do skonfigurowanych progów i retencji.

## Ściągawka tabel metadanych katalogu

Dostępne zarówno przez `make lake-sql` (jako `__ducklake_metadata_lake.<tabela>`), jak i bezpośrednio przez `make psql DB=ducklake`:

| tabela | co przechowuje |
|---|---|
| `ducklake_snapshot` | lista snapshotów (`snapshot_id`, `snapshot_time`, `schema_version`) |
| `ducklake_snapshot_changes` | podsumowanie zmian w snapshocie (`changes_made`, `author`, `commit_message`) |
| `ducklake_schema` | schematy i ich zakresy snapshotów (`schema_id`, `schema_name`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_table` | tabele i ich `table_id` (`schema_id`, `table_name`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_column` | definicje i historia kolumn (`table_id`, `column_name`, `column_type`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_view` | definicje i historia widoków (`schema_id`, `view_name`, `sql`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_data_file` | pliki Parquet tabel (`table_id`, `path`, `record_count`, `file_size_bytes`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_delete_file` | pliki usunięć powiązane z plikami danych (`table_id`, `path`, `file_size_bytes`, `begin_snapshot`, `end_snapshot`) |
| `ducklake_files_scheduled_for_deletion` | pliki czekające na fizyczne usunięcie przez `ducklake_cleanup_old_files` |
| `ducklake_metadata` | globalne parametry katalogu (np. wersja formatu, `data_path`) |
