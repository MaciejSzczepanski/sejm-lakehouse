#!/usr/bin/env bash
# Creates one login role and one database (owned by it) per application: dagster (instance
# storage) and ducklake (the DuckLake catalog). warehouse - the pre-DuckLake data warehouse,
# kept until its data is copied with `make lake-import` - only when WAREHOUSE_PG_DB is set.
#
# Idempotent: Postgres runs it automatically only on an empty data directory, and
# `make db-bootstrap` re-runs it against an existing one.
set -euo pipefail

create_role_and_db() {
    local user="$1" password="$2" db="$3"
    psql -v ON_ERROR_STOP=1 \
        --username "$POSTGRES_USER" --dbname postgres \
        -v app_user="$user" -v app_password="$password" -v app_db="$db" <<-'SQL'
		SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'app_user', :'app_password')
		WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'app_user')
		\gexec
		SELECT format('ALTER ROLE %I PASSWORD %L', :'app_user', :'app_password')
		\gexec
		SELECT format('CREATE DATABASE %I OWNER %I', :'app_db', :'app_user')
		WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'app_db')
		\gexec
		SELECT format('ALTER DATABASE %I OWNER TO %I', :'app_db', :'app_user')
		\gexec
	SQL
    # Postgres 15+ no longer lets non-owners create objects in public; the owner role
    # still needs to own the schema for Dagster's tables.
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$db" \
        -v app_user="$user" <<-'SQL'
		SELECT format('ALTER SCHEMA public OWNER TO %I', :'app_user')
		\gexec
	SQL
}

create_role_and_db "$DAGSTER_PG_USERNAME" "$DAGSTER_PG_PASSWORD" "$DAGSTER_PG_DB"
create_role_and_db "$DUCKLAKE_PG_USERNAME" "$DUCKLAKE_PG_PASSWORD" "$DUCKLAKE_PG_DB"
if [ -n "${WAREHOUSE_PG_DB:-}" ]; then
    create_role_and_db "$WAREHOUSE_PG_USERNAME" "$WAREHOUSE_PG_PASSWORD" "$WAREHOUSE_PG_DB"
fi
