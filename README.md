# mpwi-ai-1-1

## Struktura projektu

- `src/mpwi_ai_1_1/` — logika biznesowa, niezależna od frameworka orkiestracji.
- `orchestration/` — kod Dagstera (assety, definicje, konfiguracja wdrożenia), który wywołuje logikę z `src/`.
- `transform/` — projekt dbt (modele SQL na bazie `warehouse`), widoczny w Dagsterze jako assety.

## dbt (`transform/`)

Warstwy i schematy w bazie `warehouse`:

| schemat | kto zarządza | co zawiera |
|---|---|---|
| `raw` | alembic + assety Pythonowe | dane z API (źródło dbt `source('raw', …)`) |
| `derived` | alembic + assety Pythonowe | wyliczenia w Pythonie, np. duplikaty interpelacji (źródło dbt `source('derived', …)`) |
| `staging` | dbt (`models/staging/`, widoki) | 1:1 ze źródłem (`raw` i `derived`): nazwy, typy, czyszczenie |
| `intermediate` | dbt (`models/intermediate/`) | modele `int_` między staging a marts, gdy będą potrzebne |
| `marts` | dbt (`models/marts/`, tabele) | modele analityczne |

Podział idzie po właścicielu: schemat należy albo do alembica i Dagstera, albo do dbt. Wszystko, co
nie powstaje w dbt, jest dla dbt źródłem, także tabele policzone w Pythonie. `source()` występuje tylko
w `models/staging/`, więc modele niżej nie rozróżniają, czy dane przyszły z API, czy z Pythona.

Nazwa schematu z `+schema` jest brana dosłownie (`macros/generate_schema_name.sql`). Źródło `raw.prints`
ma w Dagsterze ten sam klucz co asset `raw/prints`, więc modele dbt są w grafie od razu za assetami
ingestii, a testy dbt widać jako asset checks.

```bash
make dbt ARGS=deps                      # po zmianie packages.yml
make dbt ARGS="build -s staging"        # dbt z hosta (localhost:PG_HOST_PORT), domyślnie `build`
make dbt ARGS="show -s stg_sejm__prints"
make dbt-reload                         # Dagster przeparsowuje projekt i widzi nowe/zmienione modele
```

Profil (`transform/profiles.yml`) bierze połączenie z tych samych `WAREHOUSE_PG_*` co alembic. W kontenerze
`orchestration-code` artefakty dbt (manifest, `dbt_packages`, logi) lądują w `/tmp/dbt`, poza bind mountem.

## Uruchomienie (Dagster + Postgres w Dockerze)

```bash
cp .env.example .env.dev   # i ustaw prawdziwe hasła (bez znaku `$` - compose go interpoluje)
make up                    # build + start; migracje alembic wykonują się automatycznie
make help                  # cele, zmienne i przykłady
```

Cała konfiguracja pochodzi z `.env.dev`. Inny plik można wskazać przez `make <cel> ENV_FILE=.env.prod`.

UI Dagstera będzie dostępne pod adresem [http://localhost:3000](http://localhost:3000).

Architektura:
- `postgres`: jeden silnik i dwie bazy, każda z własną rolą:
  - `dagster` (run/event-log/schedule storage),
  - `warehouse` (dane aplikacji, schemat zarządzany przez alembic).

  Role i bazy tworzy `docker/postgres/initdb/10-create-databases.sh`.
- `migrate`: jednorazowe `alembic upgrade head`. `orchestration-code` startuje dopiero po jego sukcesie.
- `orchestration-code`: serwer gRPC serwujący kod z `orchestration/`.
- `dagster-webserver` i `dagster-daemon`.

### Migracje (baza `warehouse`)

```bash
make db-upgrade                 # do head (lub REV=<rewizja>)
make db-downgrade REV=-1        # REV jest wymagany: -1, <rewizja>, base
make db-revision MSG="opis"     # nowy plik w src/sejm/db/versions/
make db-current                 # aktualna wersja
make db-history                 # historia rewizji
```

### Zrzut i wczytanie baz

```bash
make db-dump                    # obie bazy -> backups/<db>_<timestamp>.dump
make db-dump DB=warehouse       # tylko jedna
make db-restore DB=warehouse FILE=backups/warehouse_….dump   # na czas restore zatrzymuje Dagstera
make psql DB=dagster            # interaktywny psql
```

### Istniejący wolumen sprzed podziału na dwie bazy

Skrypt init uruchamia się tylko na pustym `data/postgres/pgdata`. Masz dwie możliwości:
- usunąć `data/postgres/pgdata` i wykonać `make up`,
- ustawić w `.env.dev` `POSTGRES_USER`/`POSTGRES_PASSWORD` na dane dotychczasowego superusera, a następnie wykonać `docker compose --env-file .env.dev up -d postgres && make db-bootstrap && make up`. `db-bootstrap` jest idempotentny i tworzy brakujące role oraz bazy. Robimy go przed `make up`, bo bez roli `warehouse` serwis `migrate` się nie powiedzie.

## Rozwój lokalny (bez Dockera)

```bash
uv sync --group orchestration
```
