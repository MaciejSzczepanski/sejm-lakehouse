# mpwi-ai-1-1

## Struktura projektu

- `src/mpwi_ai_1_1/` — logika biznesowa, niezależna od frameworka orkiestracji.
- `orchestration/` — kod Dagstera (assety, definicje, konfiguracja wdrożenia), który wywołuje logikę z `src/`.
- `transform/` — projekt dbt (modele SQL na hurtowni DuckLake), widoczny w Dagsterze jako assety.
- `app/` — warstwa prezentacji: aplikacja Streamlit nad martami dbt.

## dbt (`transform/`)

Warstwy i schematy w hurtowni (DuckLake, katalog `lake`):

| schemat | kto zarządza | co zawiera |
|---|---|---|
| `raw` | migracje lake + assety Pythonowe | dane z API (źródło dbt `source('raw', …)`) |
| `derived` | migracje lake + assety Pythonowe | wyliczenia w Pythonie, np. duplikaty interpelacji (źródło dbt `source('derived', …)`) |
| `staging` | dbt (`models/staging/`, widoki) | 1:1 ze źródłem (`raw` i `derived`): nazwy, typy, czyszczenie |
| `int` | dbt (`models/intermediate/`; wymiary i fakty jako tabele, klocki `int_` głównie jako widoki, głosy posłów incremental) | star schema: wymiary `dim_`, fakty `fct_` i klocki `int_`, z których powstają ([niżej](#star-schema-w-int-marty-jako-fakt--wymiary)) |
| `marts` | dbt (`models/marts/`, tabele, część incremental) | modele analityczne: `obt_` (fakt złączony z wymiarami) i agregaty `agg_` |

Podział idzie po właścicielu: schemat należy albo do migracji lake i Dagstera, albo do dbt. Wszystko, co
nie powstaje w dbt, jest dla dbt źródłem, także tabele policzone w Pythonie. `source()` występuje tylko
w `models/staging/`, więc modele niżej nie rozróżniają, czy dane przyszły z API, czy z Pythona.

Nazwa schematu z `+schema` jest brana dosłownie (`macros/generate_schema_name.sql`). Źródło `raw.prints`
ma w Dagsterze ten sam klucz co asset `raw/prints`, więc modele dbt są w grafie od razu za assetami
ingestii, a testy dbt widać jako asset checks.

```bash
make dbt ARGS=deps                      # po zmianie packages.yml
make dbt ARGS="build -s staging"        # dbt z hosta (katalog na localhost:PG_HOST_PORT), domyślnie `build`
make dbt ARGS="show -s stg_sejm__prints"
make dbt-serve                          # generuje dokumentację dbt (graf zależności) i serwuje na porcie 8081 (DBT_DOCS_PORT)
make dbt-reload                         # Dagster przeparsowuje projekt i widzi nowe/zmienione modele
```

Z `DBT_PARSE_ON_LOAD=1` w pliku env (dev) każde „Reload definitions” w UI Dagstera przeparsowuje
`transform/`, więc nowe modele, testy i zmiany `ref()` widać bez `make dbt-reload`. Parsuje tylko
proces ładujący lokalizację kodu, nie runy. Po zmianie `packages.yml` nadal potrzebny jest
`make dbt-reload` (dbt deps). Sama zmiana SQL istniejącego modelu nie wymaga żadnego reloadu.

Profil (`transform/profiles.yml`, adapter `dbt-duckdb`) bierze połączenie z tych samych `DUCKLAKE_*` co
Dagster. W kontenerze `orchestration-code` artefakty dbt (manifest, `dbt_packages`, logi) lądują w
`/tmp/dbt`, poza bind mountem.

Pamięć dbt ogranicza `DBT_DUCKDB_MEMORY_LIMIT` (domyślnie `4GB`, dla wszystkich wątków dbt razem). Powyżej
limitu DuckDB zrzuca joiny i agregacje do `DBT_DUCKDB_TEMP_DIRECTORY` (domyślnie `/tmp/dbt-duckdb`).

### Zapis do `raw`: `replace` albo `append`, bez upsertów

IO manager Dagstera (`PolarsDuckLakeIOManager` w `orchestration/resources.py`) zapisuje w dwóch trybach:

| tryb | kiedy | tabele |
|---|---|---|
| `replace` (domyślny) | asset pobiera całą partycję od nowa, ponowne uruchomienie ją podmienia | m.in. głosowania i wypowiedzi (dzień posiedzenia), `derived.*` liczone dla całej kadencji, stan zakończonej kadencji (`raw/*_term_end`) |
| `append` | każda wersja rekordu zostaje jako osobny wiersz, nic nie jest usuwane | snapshoty pełnych list (`deputies`, `clubs`, `clubs_members`, których historii API nie ma, oraz `prints`), feedy zmienionych rekordów (`interpellations`, `written_questions`, `process_details`), logi prób pobrania (`committee_sitting_html`, `print_files`), odczyty OCR (`derived.print_cover_texts`) |

Tabela w trybie `append` przechowuje historię w samych danych, a nie tylko w snapshotach DuckLake, które
znikają po `ducklake_expire_snapshots`. Najnowszą wersję rekordu wybiera model staging przez
`dbt_utils.deduplicate` (implementacja dla DuckDB: `macros/deduplicate.sql`). Kolejność wersji wyznacza data
modyfikacji ze źródła, jeśli ją ma (`last_modified`, `change_date`), a potem `_loaded_at`. Unikalność
klucza sprawdza test `unique` w staging. Assety, które czytają taką tabelę same (kolejka pobierania,
teksty interpelacji, OCR), też biorą najnowszą wersję (`DISTINCT ON ... ORDER BY _loaded_at DESC`).

### Star schema w `int`, marty jako fakt + wymiary

Warstwa `int` (`models/intermediate/sejm/`) ma trzy rodzaje modeli:

| prefiks | folder | co zawiera |
|---|---|---|
| `dim_` | `dimensions/` | wymiary: posłowie, kluby, komisje, posiedzenia, głosowania i kalendarz (`dim__dates`) |
| `fct_` | `facts/` | fakty o określonym ziarnie, z kluczami wymiarów i miarami |
| `int_` | główny folder | klocki: parsowanie stanów procesu, rozpoznawanie nazwisk, okresy członkostwa, głosy (incremental) |

Wymiary i fakty są tabelami (każdy czyta kilka martów i testów), klocki przeważnie widokami. Zasady:

- Klucze są surogatowe (`dbt_utils.generate_surrogate_key`) i te same co w staging: `deputy_key` to
  (kadencja, id posła), `club_key` (kadencja, id klubu), do tego `committee_key`, `sitting_key`, `voting_key`.
  Kluczem `dim__dates` jest sama data.
- `dim_sejm__deputies` to wymiar typu 1, z atrybutami z ostatniego snapshotu API. Historia zostaje w
  `raw.deputies`.
- Klub posła w dniu zdarzenia (posiedzenia, posiedzenia komisji, wpływu interpelacji) wyznacza fakt, jako
  `club_key` z okresów członkostwa (`int_sejm__deputy_club_periods`). Dlatego `dim_sejm__clubs` zawiera
  każdy klub, który występuje w modelach, także bez nazwy z API (`niez.`, Kukiz15, kluby 9. kadencji).
- Fakt, który jest pozycją innego faktu (uwaga stenografa w wystąpieniu, autor interpelacji, poseł na
  posiedzeniu komisji), ma klucz tego faktu nadrzędnego.
- Klucze obce sprawdzają testy `relationships` w `facts/_fct_sejm__models.yml`. Odpowiadają dokładnie
  złączeniom w martach.

Mart `obt_` wybiera jeden fakt i dołącza do niego wymiary. Gdy fakt jest pozycją innego, dołącza też fakt
nadrzędny. Miary liczą się w faktach, nie w martach. Marty `agg_` agregują fakty albo OBT.

| mart | fakt | wymiary |
|---|---|---|
| `obt_sejm__deputy_party_discipline` | `fct_sejm__deputy_votes` × `fct_sejm__club_voting_lines` | głosowania, daty |
| `obt_sejm__club_voting_comparison` | `fct_sejm__club_voting_lines` (para klubów w głosowaniu) | głosowania, kluby, daty |
| `obt_sejm__statements` | `fct_sejm__statements` | posłowie (mówca, prowadzący), kluby, posiedzenia, daty |
| `obt_sejm__statement_interjections` | `fct_sejm__statement_interjections` (+ `fct_sejm__statements`) | posłowie, kluby, posiedzenia, daty |
| `obt_sejm__committee_sittings` | `fct_sejm__committee_sittings` | komisje, daty |
| `obt_sejm__committee_deputy_activity` | `fct_sejm__committee_meeting_deputies` (+ `fct_sejm__committee_sittings`) | komisje, posłowie, kluby, daty |
| `obt_sejm__inquiry` | `fct_sejm__inquiry_authors` (+ `fct_sejm__inquiries`, `fct_sejm__club_daily_size`) | posłowie, kluby, daty |
| `obt_sejm__legislative_process` | `fct_sejm__bills` (accumulating snapshot) | kluby |

Graf zależności z wymiarami i faktami pokazuje `make dbt-serve`.

### Modele incremental (głosowania)

`int_sejm__deputy_voting_electronic`, `int_sejm__deputy_voting_list` i `obt_sejm__deputy_party_discipline`
przetwarzają tylko dni posiedzeń, których jeszcze nie widziały: nowe albo załadowane ponownie od
poprzedniego uruchomienia. Dzień rozpoznają po parze `(sitting_day_key, loaded_at)`, a jego stare wiersze
podmieniają w całości (`delete+insert`). Szczegóły są w `macros/unprocessed_sitting_days.sql`.
`int_sejm__club_voting` i `fct_sejm__club_voting_lines` są małe i przeliczają się w całości. Widok
`fct_sejm__deputy_votes` łączy obie tabele głosów, więc nie trzyma kopii danych.

Pełne przebudowanie jest potrzebne po zmianie logiki modelu albo po usunięciu dnia z `raw`. Przebuduj
wtedy model razem ze wszystkim, co od niego zależy:

```bash
make dbt ARGS="build --full-refresh -s int_sejm__deputy_voting_electronic+ int_sejm__deputy_voting_list+"
```

## Warstwa prezentacji (`app/`, Streamlit)

Aplikacja jest serwisem `app` w docker-compose: `make up` ją buduje i uruchamia pod
[http://localhost:8502](http://localhost:8502) (port zmienia `APP_HOST_PORT` w pliku env). Kontener
dostaje z pliku env tylko połączenie z katalogiem (`DUCKLAKE_PG_*`), lake montuje tylko do odczytu, a
`src/` i `app/` są podmontowane z hosta, więc zmiany w kodzie widać bez przebudowy obrazu. Obraz
(`app/Dockerfile`) instaluje tylko grupę zależności `app`, bez Dagstera i dbt.

Do pracy nad aplikacją bez Dockera:

```bash
uv sync --group app
make app                        # http://localhost:8503 (APP_PORT; APP_ADDRESS=0.0.0.0 udostępnia w sieci)
```

W obu przypadkach aplikacja czyta hurtownię tak jak dbt: własne DuckDB w pamięci z lake podpiętym
przez `connect_lake(read_only=True)`. Podpięcie
`READ_ONLY` sprawia, że żaden zapis nie przejdzie, więc aplikacja może działać obok runów Dagstera i dbt.
Czyta tylko schemat `marts` (oraz `staging.stg_sejm__deputies` dla nazwisk i `seeds.terms`). Wyniki
zapytań są cache'owane przez 15 minut (`CACHE_TTL_SECONDS` w `app/common.py`), więc nowy build dbt
widać w aplikacji najpóźniej po tym czasie.

| strona | mart |
|---|---|
| Przegląd | liczby i aktywność miesięczna ze wszystkich martów, świeżość danych |
| Zgodność klubów | `agg_sejm__club_pair_votings`, `obt_sejm__club_voting_comparison` |
| Dyscyplina klubowa | `obt_sejm__deputy_party_discipline` |
| Proces legislacyjny | `obt_sejm__legislative_process` |
| Interpelacje i zapytania | `agg_sejm__club_daily_inquiries`, `obt_sejm__inquiry` |
| Wystąpienia | `obt_sejm__statements` |
| Okrzyki z sali | `obt_sejm__statement_interjections`, `agg_sejm__deputy_pair_interjections` |
| Posiedzenia komisji | `obt_sejm__committee_sittings`, `obt_sejm__committee_deputy_activity` |

`app/streamlit_app.py` to punkt wejścia (nawigacja), strony leżą w `app/views/`, a połączenie,
filtry (kadencja, definicja linii klubu) i kolory klubów w `app/common.py`. Kolor należy do klubu, a
nie do jego miejsca w rankingu. Kluby bez własnego koloru (małe, `niez.`) są zbierane w „Inne”.

## Hurtownia: DuckDB + DuckLake

Dane hurtowni to pliki Parquet w `data/ducklake/`. Katalog DuckLake (które pliki tworzą którą wersję
tabeli) leży w bazie `ducklake` w Postgresie. Każdy proces (run Dagstera, dbt, notebook) otwiera własne
DuckDB w pamięci i podpina lake jako katalog `lake` (`src/utils/db.py`, `connect_lake()`), więc wielu
piszących naraz to nie problem: DuckLake ponawia commit, który zderzył się z innym.

Katalog jest w Postgresie, a nie w SQLite ani w pliku DuckDB, bo runy Dagstera to osobne procesy (plik
DuckDB pozwala pisać tylko jednemu), backfille i dbt (`threads: 4`) piszą równolegle, a Postgres i tak
działa dla Dagstera.

Ograniczenia DuckLake, o których trzeba pamiętać:
- brak kluczy głównych, `UNIQUE`, indeksów i sekwencji. Unikalność pilnuje IO manager (w jednej transakcji
  usuwa wiersze partycji lub klucza i wstawia nowe), a sprawdzają ją testy dbt;
- katalog zapisuje bezwzględne ścieżki plików, więc `DUCKLAKE_DATA_PATH` musi wskazywać `<repo>/data/ducklake`
  (sprawdza to `make`), a kontenery montują ten katalog pod tą samą ścieżką;
- kontenery, które piszą do `data/`, działają z UID hosta (`make up` przekazuje go do compose i przejmuje
  pliki zostawione przez starsze kontenery uruchamiane jako root).

Pobrane pliki źródłowe (np. PDF-y druków poselskich) leżą poza lake, w `data/landing/`
(`src/utils/landing.py`), zapisane raz i bez zmian. Tabele `raw` trzymają ścieżkę względem tego katalogu,
więc kontenery montują go pod `/landing` (`LANDING_PATH`), a na hoście wystarczy domyślne
`<repo>/data/landing`. Kroki czytające pliki (`derived.print_cover_texts`) można przeliczać bez API.
`make db-wipe` nie rusza `data/landing/`.

```bash
make lake-sql                   # CLI duckdb z podpiętym lake, np. `from raw.deputies limit 5;`
```

Z Pythona (notebook, skrypt):

```python
from utils.db import connect_lake   # wymaga zmiennych DUCKLAKE_* (np. uv run --env-file .env.dev)
con = connect_lake()
con.sql("from staging.stg_sejm__prints limit 5").pl()
```

Przewodnik po przeglądaniu snapshotów, wersji tabel, zmian schematu, plików Parquet i utrzymaniu katalogu: [docs/ducklake.md](docs/ducklake.md).

## Uruchomienie (Dagster + Postgres w Dockerze)

```bash
cp .env.example .env.dev   # i ustaw prawdziwe hasła (bez znaku `$` - compose go interpoluje)
make up                    # build + start; migracje lake wykonują się automatycznie
make help                  # cele, zmienne i przykłady
```

Cała konfiguracja pochodzi z `.env.dev`. Inny plik można wskazać przez `make <cel> ENV_FILE=.env.prod`.

UI Dagstera będzie dostępne pod adresem [http://localhost:3000](http://localhost:3000).

Architektura:
- `postgres`: tylko metadane, dwie bazy, każda z własną rolą:
  - `dagster` (run/event-log/schedule storage),
  - `ducklake` (katalog DuckLake; same dane są w `data/ducklake/`).

  Role i bazy tworzy `docker/postgres/initdb/10-create-databases.sh`.
- `migrate`: jednorazowe `python -m sejm.lake.migrate upgrade`. `orchestration-code` startuje dopiero po
  jego sukcesie.
- `orchestration-code`: serwer gRPC serwujący kod z `orchestration/`.
- `dagster-webserver` i `dagster-daemon`.
- `app`: aplikacja Streamlit nad martami (port `APP_HOST_PORT`, domyślnie 8502), patrz
  [Warstwa prezentacji](#warstwa-prezentacji-app-streamlit).

### Dzienne snapshoty (posłowie, kluby)

API nie ma historii posłów ani klubów: `MP` i `clubs` zwracają stan z dnia, a rozwiązany klub znika razem z
członkami. `raw/deputies`, `raw/clubs` i `raw/clubs_members` mają więc partycje dzienne i pobierają tylko stan
z dzisiaj (inny dzień kończy się błędem). Uruchamia je job `daily_snapshots` z harmonogramem
`daily_snapshots_schedule` (codziennie o 6:07). Harmonogram trzeba włączyć w UI. Dzień bez snapshotu to luka w
historii, której nie da się uzupełnić później. Staging składa snapshoty w jeden obraz: każdy klub i członkostwo
z datami pierwszego i ostatniego snapshotu (`stg_sejm__clubs`, `stg_sejm__clubs_members`).

Zakończone kadencje (`closed_term_partition`, czyli kadencje z `term_partition` starsze niż `CURRENT_TERM`)
pobiera się raz, w stanie z końca kadencji: job `term_end_snapshots` (assety `raw/*_term_end`) zapisuje do tych
samych tabel z kluczem partycji równym numerowi kadencji. W odróżnieniu od snapshotów dziennych (`append`) zapisuje
w trybie `replace`, bo stan z końca kadencji już się nie zmieni: ponowne pobranie kadencji podmienia jej partycję.
Po zakończeniu kadencji, gdy podbija się `CURRENT_TERM`, trzeba go uruchomić dla tej kadencji.

### Migracje (schematy `raw` i `derived` w lake)

Migracje to pliki SQL `src/sejm/lake/migrations/NNNN_opis.sql`, wykonywane po kolei, każdy w osobnej
transakcji, i zapisywane w `meta.schema_migrations`. Downgrade'u nie ma: zmianę cofa się nową migracją.

```bash
make db-upgrade                 # wykonaj brakujące migracje
make db-revision MSG="opis"     # nowy pusty plik w src/sejm/lake/migrations/
make db-current                 # ostatnia wykonana migracja
make db-history                 # wszystkie migracje: wykonane i oczekujące
```

### Przeniesienie danych ze starej bazy `warehouse`

Jednorazowo, dopóki w `.env.dev` są jeszcze zmienne `WAREHOUSE_PG_*` starej hurtowni na Postgresie:

```bash
make up                         # tworzy bazę ducklake i schemat lake (pierwszy raz: najpierw make db-bootstrap)
make lake-import                # kopiuje raw/derived i porównuje liczby wierszy (ARGS=--truncate nadpisuje)
make dbt                        # przebudowa staging/int/marts w lake
```

Po sprawdzeniu danych można usunąć bazę `warehouse` (`DROP DATABASE` jako superuser) i zmienne
`WAREHOUSE_PG_*` z pliku env.

### Zrzut i wczytanie baz

```bash
make db-dump                    # ducklake + dagster -> backups/<db>_<timestamp>.dump
make db-dump DB=ducklake        # tylko jedna
make db-restore DB=dagster FILE=backups/dagster_….dump   # na czas restore zatrzymuje Dagstera
make psql DB=dagster            # interaktywny psql
```

Zrzut `ducklake` to tylko katalog. Pełna kopia hurtowni to ten zrzut plus `data/ducklake/`, zrobione,
gdy nic nie pisze (Dagster zatrzymany, Postgres działa):

```bash
docker compose --env-file .env.dev stop dagster-webserver dagster-daemon orchestration-code
make db-dump DB=ducklake && tar czf backups/lake_$(date +%Y%m%d).tgz data/ducklake
make up
```

### Istniejący wolumen sprzed podziału na dwie bazy

Skrypt init uruchamia się tylko na pustym `data/postgres/pgdata`. Masz dwie możliwości:
- usunąć `data/postgres/pgdata` i wykonać `make up`,
- ustawić w `.env.dev` `POSTGRES_USER`/`POSTGRES_PASSWORD` na dane dotychczasowego superusera, a następnie wykonać `docker compose --env-file .env.dev up -d postgres && make db-bootstrap && make up`. `db-bootstrap` jest idempotentny i tworzy brakujące role oraz bazy. Robimy go przed `make up`, bo bez roli `ducklake` serwis `migrate` się nie powiedzie.

## Rozwój lokalny (bez Dockera)

```bash
uv sync --group orchestration
```
