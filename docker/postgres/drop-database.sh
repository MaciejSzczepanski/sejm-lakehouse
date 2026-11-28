#!/usr/bin/env bash
# Drops one application database, terminating its open connections first.
# Usage (inside the postgres container): drop-database.sh DUCKLAKE|DAGSTER|WAREHOUSE
#
# Run by `make db-reset`, which pipes it in over stdin and then re-runs
# 10-create-databases.sh to recreate the database empty.
set -euo pipefail

var="${1:?usage: drop-database.sh DUCKLAKE|DAGSTER|WAREHOUSE}_PG_DB"
db="${!var:?$var is not set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -v db="$db" <<-'SQL'
	SELECT format('DROP DATABASE IF EXISTS %I WITH (FORCE)', :'db')
	\gexec
SQL
