# mpwi-ai-1-1

## Struktura projektu

- `src/mpwi_ai_1_1/` — logika biznesowa, niezależna od frameworka orkiestracji.
- `orchestration/` — kod Dagstera (assety, definicje, konfiguracja wdrożenia), który wywołuje logikę z `src/`.

## Uruchomienie (Dagster + Postgres w Dockerze)

```bash
cp .env.example .env   # i ustaw prawdziwe hasło DAGSTER_PG_PASSWORD
docker compose up --build
```

UI Dagstera będzie dostępne pod adresem [http://localhost:3000](http://localhost:3000).

Architektura: `postgres` (run/event-log/schedule storage) + `orchestration-code` (serwer gRPC serwujący kod z `orchestration/`) + `dagster-webserver` + `dagster-daemon`.

## Rozwój lokalny (bez Dockera)

```bash
uv sync --group orchestration
```
