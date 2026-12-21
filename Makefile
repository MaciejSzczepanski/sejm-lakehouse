# Stack, lake migrations and database dumps. `make` (or `make help`) lists the targets.
# APP_ENV picks the environment: its env file (.env.$(APP_ENV)) and its compose overlay
# (docker-compose.$(APP_ENV).yml), e.g. `make up APP_ENV=prod`.
#
# Warehouse data is DuckLake: Parquet files under data/ducklake (DUCKLAKE_DATA_PATH) plus a
# catalog in the `ducklake` Postgres database. Postgres also holds Dagster's instance storage.

APP_ENV  ?= dev
ENV_FILE ?= .env.$(APP_ENV)
HOST_UID := $(shell id -u)
HOST_GID := $(shell id -g)
COMPOSE  := ENV_FILE=$(ENV_FILE) HOST_UID=$(HOST_UID) HOST_GID=$(HOST_GID) \
            docker compose --env-file $(ENV_FILE) \
            -f docker-compose.yml -f docker-compose.$(APP_ENV).yml
MIGRATE  := $(COMPOSE) run --rm migrate python -m sejm.lake.migrate
# Host-side tools (dbt, lake-sql, app) use the local venv against the published
# Postgres port; the env file's DUCKLAKE_PG_HOST/PORT are the host-side values. They are for
# dev: a server has no uv, so there lake-sql runs in a container and dbt only through Dagster
# (full_refresh in the run config rebuilds incremental models).
HOST_PY  := PYTHONPATH=src uv run --env-file $(ENV_FILE) python
DBT      := DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform uv run --env-file $(ENV_FILE) dbt

# Databases of the Postgres cluster.
DATABASES        := ducklake dagster
DAGSTER_SERVICES := dagster-webserver dagster-daemon orchestration-code
BACKUP_DIR       ?= backups
DB               ?= all
DBT_DOCS_PORT    ?= 8081
APP_PORT         ?= 8503
APP_ADDRESS      ?= 127.0.0.1
REF              ?= origin/main
space            := $(subst ,, )
# Maps DB=ducklake|dagster onto the <DB>_PG_* variables of the env file.
DB_PREFIX        = $(shell echo $(DB) | tr a-z A-Z)_PG
# DB=all expands to every database, anything else to itself.
SELECTED_DBS      = $(if $(filter all,$(DB)),$(DATABASES),$(DB))

# Destructive targets ask first; YES=1 skips the prompt (e.g. in scripts).
define confirm
	@[ "$(YES)" = 1 ] || { printf '\033[31m%s\033[0m Continue? [y/N] ' "$(1)"; read ans; \
		case "$$ans" in y|Y) ;; *) echo "Aborted."; exit 1;; esac; }
endef

.DEFAULT_GOAL := help
.PHONY: help env-check data-perms up down build logs ps deploy \
        db-bootstrap db-upgrade db-revision db-current db-history \
        lake-sql \
        db-dump db-restore psql db-reset db-wipe _require-single-db dbt dbt-serve dbt-reload app test lint hooks

##@ General

help: ## Show this help: targets, variables and examples
	@printf "\nUsage: make \033[36m<target>\033[0m [VAR=value ...]\n"
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)} \
		/^[a-z][a-zA-Z_-]*:.*## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@printf "\n\033[1mVariables\033[0m\n"
	@printf "  \033[33m%-14s\033[0m %s\n" \
		"APP_ENV" "dev|prod: env file and compose overlay (current: $(APP_ENV))" \
		"ENV_FILE" "env file with the configuration (current: $(ENV_FILE))" \
		"DB" "database: $(subst $(space),|,$(DATABASES)); db-dump and db-reset also take all (default)" \
		"MSG" "message for db-revision" \
		"FILE" "dump file for db-restore" \
		"ARGS" "arguments for dbt or test, e.g. ARGS=\"build -s stg_sejm__prints\"" \
		"DBT_DOCS_PORT" "port for dbt-serve (current: $(DBT_DOCS_PORT))" \
		"APP_PORT" "port for app on the host (current: $(APP_PORT)); the compose service: APP_HOST_PORT, default 8502" \
		"APP_ADDRESS" "address app listens on (current: $(APP_ADDRESS); 0.0.0.0 for the network)" \
		"BACKUP_DIR" "where db-dump writes (current: $(BACKUP_DIR))" \
		"SERVICE" "single service for logs" \
		"YES" "YES=1 skips the confirmation of db-reset/db-wipe" \
		"REF" "commit or ref for deploy (current: $(REF))"
	@printf "\n\033[1mExamples\033[0m\n"
	@printf "  %s\n" \
		"make up" \
		"make dbt ARGS=\"build -s staging\"" \
		"make dbt-serve" \
		"make app" \
		"make db-revision MSG=\"add votes table\"" \
		"make lake-sql" \
		"make db-dump DB=ducklake" \
		"make db-restore DB=dagster FILE=backups/dagster_20261026_120000.dump" \
		"make psql DB=dagster" \
		"make logs SERVICE=migrate" \
		"make deploy APP_ENV=prod" \
		"make db-reset DB=ducklake"
	@echo

env-check:
	@test -f $(ENV_FILE) || { echo "$(ENV_FILE) missing - cp .env.example $(ENV_FILE), or set APP_ENV=prod on the server"; exit 1; }
	@# Host tools write where DUCKLAKE_DATA_PATH says, containers write to ./data/ducklake
	@# mounted at that path: anything else would split the lake in two.
	@grep -q "^DUCKLAKE_DATA_PATH=[\"']\?$(CURDIR)/data/ducklake/\?[\"']\?$$" $(ENV_FILE) || { \
		echo "$(ENV_FILE): set DUCKLAKE_DATA_PATH=$(CURDIR)/data/ducklake"; exit 1; }

# Containers that write to the working tree run as the host user; files earlier root-run
# containers left behind (Dagster data, dagster-dbt's lock file in transform/) are handed over
# to it - from a container, as they are root-owned.
data-perms:
	@docker run --rm -v "$(CURDIR)/data:/data" -v "$(CURDIR)/transform:/transform" postgres:17 \
		sh -c 'chown -R $(HOST_UID):$(HOST_GID) /data/dagster /data/ducklake /data/landing && \
			find /transform -maxdepth 1 -name "*.concurrent-update-lock" \
				-exec chown $(HOST_UID):$(HOST_GID) {} +'

##@ Stack

up: env-check data-perms ## Build and start the stack (applies pending lake migrations first)
	@# --wait fails when a service does not become healthy, so a broken deploy shows up red.
	$(COMPOSE) up -d --build --wait --wait-timeout 300

down: env-check ## Stop and remove the containers
	$(COMPOSE) down

build: env-check ## Build the images
	$(COMPOSE) build

logs: env-check ## Follow logs (SERVICE=<name> for one service)
	$(COMPOSE) logs -f $(SERVICE)

ps: env-check ## Container status
	$(COMPOSE) ps -a

# CI runs this on the server for every green commit on main (scripts/ci-deploy.sh).
deploy: env-check ## Server only: check out REF, build, wait for Dagster's runs, restart
	@[ "$(APP_ENV)" = prod ] || { echo "deploy moves the checkout to REF: run it on the server, APP_ENV=prod"; exit 1; }
	git fetch --quiet origin
	git checkout --quiet --detach $(REF)
	@git log -1 --format='deploying %h %s'
	@# The build comes before the wait: the stack keeps running meanwhile, and the recreate
	@# that follows the wait takes seconds, so a run that starts in between is unlikely.
	$(MAKE) build
	@if [ -n "$$($(COMPOSE) ps -q --status running dagster-daemon)" ]; then \
		$(COMPOSE) exec -T dagster-daemon python - < scripts/wait_for_idle.py; fi
	$(MAKE) up

##@ Lake (DuckLake warehouse)

db-bootstrap: env-check ## Create missing roles/databases on an existing data volume
	@# The container reads the env file only when it is created: `up` recreates it if the
	@# env file changed since, so the script sees newly added *_PG_* variables.
	$(COMPOSE) up -d --wait postgres
	$(COMPOSE) exec postgres bash /docker-entrypoint-initdb.d/10-create-databases.sh

db-upgrade: env-check ## Apply pending migrations from src/sejm/lake/migrations
	$(MIGRATE) upgrade

db-revision: ## New empty SQL migration: MSG="describe the change"
	@test -n "$(MSG)" || { echo 'MSG is required, e.g. make db-revision MSG="add votes table"'; exit 1; }
	PYTHONPATH=src uv run python -m sejm.lake.migrate new "$(MSG)"

db-current: env-check ## Last applied lake migration
	$(MIGRATE) current

db-history: env-check ## Lake migrations, applied or pending
	$(MIGRATE) history

# $(1): the python that renders the statements attaching the lake. They carry the password, so
# they go through a pipe, not a file or an argument. The duckdb of the duckdb-cli package is a
# Python wrapper that closes inherited descriptors: hence the shell's own, by its /proc path,
# instead of a plain `-init <(...)`.
lake_cli = bash -c 'exec 3< <($(1) -c "from utils.db import lake_init_sql; \
	print(\"INSTALL ducklake; INSTALL postgres; LOAD ducklake; LOAD postgres;\"); \
	print(\";\n\".join(lake_init_sql()) + \";\")"); duckdb -init /proc/$$$$/fd/3'

lake-sql: env-check ## Interactive duckdb CLI with the lake attached (default catalog)
ifeq ($(APP_ENV),prod)
	@# A container of its own, so a deploy that recreates the code server does not end the
	@# session. --no-deps: a query must not recreate Postgres because its configuration
	@# changed. -T when SQL is piped in: there is no terminal to attach then.
	@$(COMPOSE) run --rm --no-deps $$(test -t 0 || echo -T) migrate $(call lake_cli,python)
else
	@$(call lake_cli,$(HOST_PY))
endif

##@ dbt (transform/)

dbt: env-check ## dbt CLI on the host: ARGS="build -s stg_sejm__prints" (default: build)
	$(DBT) $(or $(ARGS),build)

dbt-serve: env-check ## Generate and serve dbt docs (lineage graph) on DBT_DOCS_PORT
	$(DBT) docs generate
	$(DBT) docs serve --port $(DBT_DOCS_PORT)

dbt-reload: env-check ## Re-parse transform/ in the code server so Dagster sees changed models
	$(COMPOSE) exec orchestration-code rm -rf /tmp/dbt/target
	$(COMPOSE) restart orchestration-code

##@ Presentation (app/)

# Reads the marts through a READ_ONLY attach of the lake (app/common.py), so it can run while
# Dagster and dbt write. `make up` also runs it as the compose service `app` (APP_HOST_PORT,
# default 8502); this target is for working on the app with the local venv, on another port.
app: env-check ## Streamlit app on the host, APP_PORT (the stack serves it too: service app, APP_HOST_PORT)
	PYTHONPATH=src uv run --env-file $(ENV_FILE) --group app streamlit run app/streamlit_app.py \
		--server.port $(APP_PORT) --server.address $(APP_ADDRESS) --server.headless true --browser.gatherUsageStats false

##@ Tests and linting

test: ## pytest on the host: ARGS="-k retry" (default: all; no network, no database)
	uv run pytest $(ARGS)

lint: ## ruff (fixes and formats) and sqlfluff on all tracked files, as the commit hook does
	uv run pre-commit run --all-files

# --allow-missing-config: branches from before .pre-commit-config.yaml can still be committed to.
hooks: ## Install the git hook that lints staged files on commit (once per clone)
	uv run pre-commit install --allow-missing-config

##@ Dumps

_require-single-db:
	@case " $(DATABASES) " in *" $(DB) "*) ;; \
		*) echo "DB must be one of: $(DATABASES) (got '$(DB)')"; exit 1;; esac

# DB=ducklake dumps the catalog only: a full lake backup is that dump plus data/ducklake,
# both taken while Dagster is stopped. Restored without those files, a dump works for a week
# at most: lake_cleanup deletes the files of older table versions.
ifeq ($(DB),all)
db-dump: env-check ## Dump to BACKUP_DIR (DB=all|ducklake|dagster, default all)
	@for db in $(DATABASES); do $(MAKE) --no-print-directory db-dump DB=$$db || exit 1; done
else
db-dump: env-check _require-single-db
	@mkdir -p $(BACKUP_DIR)
	@file=$(BACKUP_DIR)/$(DB)_$$(date +%Y%m%d_%H%M%S).dump; \
	$(COMPOSE) exec -T postgres sh -c 'pg_dump -U "$$POSTGRES_USER" -Fc -d "$$$(DB_PREFIX)_DB"' > $$file \
		&& echo "$(DB) -> $$file" || { rm -f $$file; exit 1; }
endif

db-restore: env-check _require-single-db ## Restore DB=ducklake|dagster FILE=<dump> (stops Dagster meanwhile)
	@test -f "$(FILE)" || { echo "FILE=<path to .dump> is required"; exit 1; }
	$(COMPOSE) stop $(DAGSTER_SERVICES)
	$(COMPOSE) exec -T postgres sh -c 'pg_restore -U "$$POSTGRES_USER" --clean --if-exists \
		--no-owner --role="$$$(DB_PREFIX)_USERNAME" -d "$$$(DB_PREFIX)_DB"' < $(FILE); \
	status=$$?; $(COMPOSE) start $(DAGSTER_SERVICES); exit $$status

psql: env-check _require-single-db ## Interactive psql: DB=ducklake|dagster
	$(COMPOSE) exec postgres sh -c 'psql -U "$$$(DB_PREFIX)_USERNAME" -d "$$$(DB_PREFIX)_DB"'

##@ Reset

db-reset: env-check ## Drop + recreate databases, then migrate (DB=all|ducklake|dagster, default all)
	@case "$(DB)" in all|ducklake|dagster) ;; \
		*) echo "DB must be one of: all $(DATABASES) (got '$(DB)')"; exit 1;; esac
	$(call confirm,All data in: $(SELECTED_DBS) will be DELETED$(if $(filter ducklake,$(SELECTED_DBS)), (with the Parquet files in data/ducklake)).)
	@running=$$($(COMPOSE) ps -q --status running $(DAGSTER_SERVICES)); \
	$(COMPOSE) stop $(DAGSTER_SERVICES) && \
	dropped=1 && for db in $(SELECTED_DBS); do \
		echo "Dropping $$db"; \
		$(COMPOSE) exec -T postgres bash -s -- $$(echo $$db | tr a-z A-Z) \
			< docker/postgres/drop-database.sh || { dropped=0; break; }; \
	done && [ "$$dropped" = 1 ] && \
	$(if $(filter ducklake,$(SELECTED_DBS)),find data/ducklake -mindepth 1 ! -name .gitkeep -delete &&) \
	$(COMPOSE) exec -T postgres bash /docker-entrypoint-initdb.d/10-create-databases.sh && \
	$(MIGRATE) upgrade; \
	status=$$?; \
	if [ -n "$$running" ]; then $(COMPOSE) start $(DAGSTER_SERVICES); fi; \
	exit $$status

db-wipe: env-check ## Delete the whole Postgres data dir and the lake files; next `make up` re-inits
	$(call confirm,The ENTIRE Postgres cluster (data/postgres/pgdata) and all lake files (data/ducklake) will be DELETED.)
	$(COMPOSE) down
	@# The data dir belongs to the container's postgres uid, so delete it from a container.
	docker run --rm -v "$(CURDIR)/data/postgres:/data" postgres:17 rm -rf /data/pgdata
	@# Without the catalog the Parquet files are unreachable.
	docker run --rm -v "$(CURDIR)/data/ducklake:/data" postgres:17 \
		find /data -mindepth 1 ! -name .gitkeep -delete
	@echo "Wiped. Run 'make up' to initialise a fresh cluster."
