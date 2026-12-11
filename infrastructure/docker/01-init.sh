#!/bin/sh
set -eu
export AXI_APP_BOOT_PASSWORD="$(cat /run/axi/axi_app/value)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password AXI_APP_BOOT_PASSWORD
CREATE ROLE axi_app LOGIN PASSWORD :'app_password' NOSUPERUSER NOBYPASSRLS;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE EXTENSION vector;
SQL
