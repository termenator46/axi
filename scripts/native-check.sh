#!/usr/bin/env bash
# Start a private disposable cluster on loopback, run the suite, restart PostgreSQL and verify rows.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${PG_BIN:?Set PG_BIN to a PostgreSQL 16 bin directory with pgvector installed}"
: "${REDIS_BIN:?Set REDIS_BIN to a Redis 8 redis-server executable}"
export PATH="$PWD/.venv/bin:$PG_BIN:$PATH"
scratch=$(mktemp -d)
chmod 700 "$scratch"
cleanup() {
    for pid in "${api_pid:-}" "${worker_pid:-}" "${redis_pid:-}" "${pg_pid:-}"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
    done
    rm -rf -- "$scratch"
}
trap cleanup EXIT
read -r pg_port redis_port api_port < <(python - <<'PY'
import socket
sockets=[socket.socket() for _ in range(3)]
for s in sockets: s.bind(("127.0.0.1",0))
print(*(s.getsockname()[1] for s in sockets))
PY
)
export PGPASSWORD=$(python -c 'import secrets; print(secrets.token_hex(32))')
export AXI_APP_BOOT_PASSWORD=$(python -c 'import secrets; print(secrets.token_hex(32))')
redis_password=$(python -c 'import secrets; print(secrets.token_hex(32))')
printf '%s\n' "$PGPASSWORD" > "$scratch/pgpass"
printf 'requirepass %s\n' "$redis_password" > "$scratch/redis.conf"
initdb -D "$scratch/data" -U axi_owner --pwfile="$scratch/pgpass" -A scram-sha-256 --no-locale --encoding=UTF8 >"$scratch/init.log"
start_postgres() {
    postgres -D "$scratch/data" -h 127.0.0.1 -p "$pg_port" -c unix_socket_directories='' >"$scratch/postgres.log" 2>&1 &
    pg_pid=$!
    for _ in {1..100}; do
        if pg_isready -h 127.0.0.1 -p "$pg_port" -U axi_owner -d postgres >/dev/null; then return; fi
        sleep 0.1
    done
    cat "$scratch/postgres.log" >&2
    return 1
}
start_postgres
"$REDIS_BIN" "$scratch/redis.conf" --port "$redis_port" --bind 127.0.0.1 --save '' --dir "$scratch" >"$scratch/redis.log" 2>&1 &
redis_pid=$!
export PGHOST=127.0.0.1 PGPORT="$pg_port" PGUSER=axi_owner PGDATABASE=postgres
psql -v ON_ERROR_STOP=1 <<'SQL'
\getenv app_password AXI_APP_BOOT_PASSWORD
CREATE ROLE axi_app LOGIN PASSWORD :'app_password' NOSUPERUSER NOBYPASSRLS;
CREATE EXTENSION vector;
SELECT version(), extversion FROM pg_extension WHERE extname='vector';
SQL
"$REDIS_BIN" --version
export AXI_TEST_APP_URL="postgresql+psycopg://axi_app:$AXI_APP_BOOT_PASSWORD@127.0.0.1:$pg_port/postgres"
export AXI_TEST_OWNER_URL="postgresql+psycopg://axi_owner:$PGPASSWORD@127.0.0.1:$pg_port/postgres"
export AXI_DATABASE_URL="$AXI_TEST_APP_URL" AXI_REDIS_URL="redis://:$redis_password@127.0.0.1:$redis_port/15"
AXI_ENABLED_PROVIDERS=demo pytest -q
AXI_DATABASE_URL="$AXI_TEST_OWNER_URL" alembic upgrade head
uvicorn apps.api.axi.main:create_app --factory --port "$api_port" --no-access-log --no-proxy-headers >"$scratch/api.log" 2>&1 &
api_pid=$!
AXI_FIXTURE_ORIGIN="http://127.0.0.1:$api_port" python -m apps.worker.main >"$scratch/worker.log" 2>&1 &
worker_pid=$!
AXI_SMOKE_BASE="http://127.0.0.1:$api_port" AXI_DATABASE_URL="$AXI_TEST_OWNER_URL" python -m scripts.http_smoke
if [[ -n "${AXI_LIVE_OUTPUT:-}" ]]; then
    AXI_SMOKE_BASE="http://127.0.0.1:$api_port" AXI_DATABASE_URL="$AXI_TEST_OWNER_URL" python -m scripts.live_validation
fi
python - <<'PYTHON'
import os
import socket
from redis import Redis
with Redis.from_url(os.environ["AXI_REDIS_URL"]) as client:
    key = "axi:worker:heartbeat:" + socket.gethostname()
    assert client.get(key) == b"ready" and 0 < client.ttl(key) <= 60
    print("Redis heartbeat verified: worker ready with a live expiry.")
PYTHON
probe=()
if [[ -n "${AXI_BENCHMARK_OUTPUT:-}" ]]; then probe+=(--benchmark "$AXI_BENCHMARK_OUTPUT"); fi
if [[ "${AXI_BROWSER_TEST:-0}" == 1 ]]; then probe+=(--browser); fi
if [[ "${AXI_LOCAL_MODEL_TEST:-0}" == 1 ]]; then probe+=(--local-model); fi
if (( ${#probe[@]} )); then
  AXI_SMOKE_BASE="http://127.0.0.1:$api_port" AXI_DATABASE_URL="$AXI_TEST_OWNER_URL" python -m scripts.release_probe "${probe[@]}"
fi
curl -fsS "http://127.0.0.1:$api_port/metrics" > "$scratch/api-metrics"
curl -fsS http://127.0.0.1:9101/metrics > "$scratch/worker-metrics"
rg_check() { grep -Eq "$1" "$2"; }
rg_check '^axi_http_requests_total' "$scratch/api-metrics"
rg_check '^axi_tool_seconds_count' "$scratch/worker-metrics"
rg_check '^axi_workflow_seconds_count [1-9]' "$scratch/worker-metrics"
echo "Prometheus exposition verified on running API and worker."
AXI_SMOKE_BASE="http://127.0.0.1:$api_port" AXI_DATABASE_URL="$AXI_TEST_OWNER_URL" python -m scripts.restart_probe park "$scratch/recovery.json"
fingerprint_sql="SELECT run_id::text || '/' || seq || '/' || kind FROM workflow_events ORDER BY run_id,seq"
before=$(psql -v ON_ERROR_STOP=1 -Atc "$fingerprint_sql")
[[ -n "$before" ]]
kill "$worker_pid" "$api_pid"
wait "$worker_pid" || true
wait "$api_pid" || true
unset worker_pid api_pid
pg_ctl -D "$scratch/data" -m fast -w stop >/dev/null
wait "$pg_pid"
start_postgres
after=$(psql -v ON_ERROR_STOP=1 -Atc "$fingerprint_sql")
[[ "$before" == "$after" ]]
echo "Restart verification passed: identical run UUIDs, sequence numbers and event types."

uvicorn apps.api.axi.main:create_app --factory --port "$api_port" --no-access-log --no-proxy-headers >"$scratch/api.log" 2>&1 &
api_pid=$!
AXI_FIXTURE_ORIGIN="http://127.0.0.1:$api_port" python -m apps.worker.main >"$scratch/worker.log" 2>&1 &
worker_pid=$!
AXI_SMOKE_BASE="http://127.0.0.1:$api_port" python -m scripts.restart_probe resume "$scratch/recovery.json"
