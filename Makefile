# Stack, alembic migrations and database dumps. `make` (or `make help`) lists the targets.
# Every target reads its configuration from ENV_FILE, e.g. `make up ENV_FILE=.env.prod`.

ENV_FILE ?= .env.dev
COMPOSE  := ENV_FILE=$(ENV_FILE) docker compose --env-file $(ENV_FILE)
ALEMBIC  := $(COMPOSE) run --rm migrate alembic -c src/sejm/db/alembic.ini
# dbt runs on the host (local venv) against the published Postgres port; the env file's
# WAREHOUSE_PG_HOST/PORT are the host-side values.
DBT      := DBT_PROJECT_DIR=transform DBT_PROFILES_DIR=transform uv run --env-file $(ENV_FILE) dbt

DATABASES        := warehouse dagster
DAGSTER_SERVICES := dagster-webserver dagster-daemon orchestration-code
BACKUP_DIR       ?= backups
DB               ?= all
REV              ?=
space            := $(subst ,, )
# Maps DB=warehouse|dagster onto the WAREHOUSE_PG_*/DAGSTER_PG_* variables of the env file.
DB_PREFIX         = $(shell echo $(DB) | tr a-z A-Z)_PG
# DB=all expands to every database, anything else to itself.
SELECTED_DBS      = $(if $(filter all,$(DB)),$(DATABASES),$(DB))

# Destructive targets ask first; YES=1 skips the prompt (e.g. in scripts).
define confirm
	@[ "$(YES)" = 1 ] || { printf '\033[31m%s\033[0m Continue? [y/N] ' "$(1)"; read ans; \
		case "$$ans" in y|Y) ;; *) echo "Aborted."; exit 1;; esac; }
endef

.DEFAULT_GOAL := help
.PHONY: help env-check up down build logs ps \
        db-bootstrap db-upgrade db-downgrade db-revision db-current db-history \
        db-dump db-restore psql db-reset db-wipe _require-single-db dbt dbt-reload

##@ General

help: ## Show this help: targets, variables and examples
	@printf "\nUsage: make \033[36m<target>\033[0m [VAR=value ...]\n"
	@awk 'BEGIN {FS = ":.*## "} \
		/^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)} \
		/^[a-z][a-zA-Z_-]*:.*## / {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@printf "\n\033[1mVariables\033[0m\n"
	@printf "  \033[33m%-14s\033[0m %s\n" \
		"ENV_FILE" "env file with the configuration (current: $(ENV_FILE))" \
		"DB" "database: $(subst $(space),|,$(DATABASES)); db-dump also takes all (default)" \
		"REV" "alembic revision: head, -1, base, <id> (db-upgrade defaults to head)" \
		"MSG" "message for db-revision" \
		"FILE" "dump file for db-restore" \
		"ARGS" "arguments for dbt, e.g. ARGS=\"build -s stg_sejm__prints\"" \
		"BACKUP_DIR" "where db-dump writes (current: $(BACKUP_DIR))" \
		"SERVICE" "single service for logs" \
		"YES" "YES=1 skips the confirmation of db-reset/db-wipe"
	@printf "\n\033[1mExamples\033[0m\n"
	@printf "  %s\n" \
		"make up" \
		"make db-downgrade REV=-1" \
		"make dbt ARGS=\"build -s staging\"" \
		"make db-revision MSG=\"add votes table\"" \
		"make db-dump DB=warehouse" \
		"make db-restore DB=warehouse FILE=backups/warehouse_20261026_120000.dump" \
		"make psql DB=dagster" \
		"make logs SERVICE=migrate" \
		"make db-reset DB=warehouse"
	@echo

env-check:
	@test -f $(ENV_FILE) || { echo "$(ENV_FILE) missing - cp .env.example $(ENV_FILE)"; exit 1; }

##@ Stack

up: env-check ## Build and start the stack (runs alembic upgrade head first)
	$(COMPOSE) up -d --build

down: env-check ## Stop and remove the containers
	$(COMPOSE) down

build: env-check ## Build the images
	$(COMPOSE) build

logs: env-check ## Follow logs (SERVICE=<name> for one service)
	$(COMPOSE) logs -f $(SERVICE)

ps: env-check ## Container status
	$(COMPOSE) ps -a

##@ Migrations (warehouse database)

db-bootstrap: env-check ## Create missing roles/databases on an existing data volume
	$(COMPOSE) exec postgres bash /docker-entrypoint-initdb.d/10-create-databases.sh

db-upgrade: env-check ## alembic upgrade (REV=head by default)
	$(ALEMBIC) upgrade $(or $(REV),head)

db-downgrade: env-check ## alembic downgrade REV=<-1|revision|base> (REV is required)
	@test -n "$(REV)" || { echo "REV is required, e.g. make db-downgrade REV=-1"; exit 1; }
	$(ALEMBIC) downgrade $(REV)

db-revision: env-check ## New empty migration: MSG="describe the change"
	@test -n "$(MSG)" || { echo 'MSG is required, e.g. make db-revision MSG="add votes table"'; exit 1; }
	$(COMPOSE) run --rm --user $$(id -u):$$(id -g) migrate \
		alembic -c src/sejm/db/alembic.ini revision -m "$(MSG)"

db-current: env-check ## Current alembic revision
	$(ALEMBIC) current

db-history: env-check ## Alembic revision history
	$(ALEMBIC) history --verbose

##@ dbt (transform/)

dbt: env-check ## dbt CLI on the host: ARGS="build -s stg_sejm__prints" (default: build)
	$(DBT) $(or $(ARGS),build)

dbt-reload: env-check ## Re-parse transform/ in the code server so Dagster sees changed models
	$(COMPOSE) exec orchestration-code rm -rf /tmp/dbt/target
	$(COMPOSE) restart orchestration-code

##@ Dumps

_require-single-db:
	@case "$(DB)" in warehouse|dagster) ;; \
		*) echo "DB must be one of: $(DATABASES) (got '$(DB)')"; exit 1;; esac

ifeq ($(DB),all)
db-dump: env-check ## Dump to BACKUP_DIR (DB=all|warehouse|dagster, default all)
	@for db in $(DATABASES); do $(MAKE) --no-print-directory db-dump DB=$$db || exit 1; done
else
db-dump: env-check _require-single-db
	@mkdir -p $(BACKUP_DIR)
	@file=$(BACKUP_DIR)/$(DB)_$$(date +%Y%m%d_%H%M%S).dump; \
	$(COMPOSE) exec -T postgres sh -c 'pg_dump -U "$$POSTGRES_USER" -Fc -d "$$$(DB_PREFIX)_DB"' > $$file \
		&& echo "$(DB) -> $$file" || { rm -f $$file; exit 1; }
endif

db-restore: env-check _require-single-db ## Restore DB=warehouse|dagster FILE=<dump> (stops Dagster meanwhile)
	@test -f "$(FILE)" || { echo "FILE=<path to .dump> is required"; exit 1; }
	$(COMPOSE) stop $(DAGSTER_SERVICES)
	$(COMPOSE) exec -T postgres sh -c 'pg_restore -U "$$POSTGRES_USER" --clean --if-exists \
		--no-owner --role="$$$(DB_PREFIX)_USERNAME" -d "$$$(DB_PREFIX)_DB"' < $(FILE); \
	status=$$?; $(COMPOSE) start $(DAGSTER_SERVICES); exit $$status

psql: env-check _require-single-db ## Interactive psql: DB=warehouse|dagster
	$(COMPOSE) exec postgres sh -c 'psql -U "$$$(DB_PREFIX)_USERNAME" -d "$$$(DB_PREFIX)_DB"'

##@ Reset

db-reset: env-check ## Drop + recreate databases, then migrate (DB=all|warehouse|dagster, default all)
	@case "$(DB)" in all|warehouse|dagster) ;; \
		*) echo "DB must be one of: all $(DATABASES) (got '$(DB)')"; exit 1;; esac
	$(call confirm,All data in: $(SELECTED_DBS) will be DELETED.)
	@running=$$($(COMPOSE) ps -q --status running $(DAGSTER_SERVICES)); \
	$(COMPOSE) stop $(DAGSTER_SERVICES) && \
	dropped=1 && for db in $(SELECTED_DBS); do \
		echo "Dropping $$db"; \
		$(COMPOSE) exec -T postgres bash -s -- $$(echo $$db | tr a-z A-Z) \
			< docker/postgres/drop-database.sh || { dropped=0; break; }; \
	done && [ "$$dropped" = 1 ] && \
	$(COMPOSE) exec -T postgres bash /docker-entrypoint-initdb.d/10-create-databases.sh && \
	$(ALEMBIC) upgrade head; \
	status=$$?; \
	if [ -n "$$running" ]; then $(COMPOSE) start $(DAGSTER_SERVICES); fi; \
	exit $$status

db-wipe: env-check ## Delete the whole Postgres data dir; next `make up` re-inits from ENV_FILE
	$(call confirm,The ENTIRE Postgres cluster (data/postgres/pgdata) will be DELETED.)
	$(COMPOSE) down
	@# The data dir belongs to the container's postgres uid, so delete it from a container.
	docker run --rm -v "$(CURDIR)/data/postgres:/data" postgres:17 rm -rf /data/pgdata
	@echo "Wiped. Run 'make up' to initialise a fresh cluster."
