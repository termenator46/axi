#!/bin/sh
set -eu

# Only this invocation's uniquely named project and volumes are removed.
project="axi-smoke-$(date +%s)-$$"
export AXI_API_PORT=0 AXI_WEB_PORT=0

run_compose() {
    docker compose --project-name "$project" --profile quality "$@"
}

cleanup() {
    status=$?
    trap - EXIT

    if [ "$status" -ne 0 ]; then
        echo "=== AXI Docker Smoke Test FAILED ==="

        echo "=== Container Status ==="
        run_compose ps -a || true

        echo "=== Worker Logs ==="
        run_compose logs --no-color --tail=200 worker || true

        echo "=== Worker Healthcheck ==="
        worker_id=$(run_compose ps -a -q worker 2>/dev/null || true)

        if [ -n "$worker_id" ]; then
            docker inspect --format '{{json .State.Health}}' "$worker_id" || true
        fi

        echo "=== API Logs ==="
        run_compose logs --no-color --tail=100 api || true

        echo "=== Redis Logs ==="
        run_compose logs --no-color --tail=50 redis || true

        echo "=== PostgreSQL Logs ==="
        run_compose logs --no-color --tail=100 postgres || true
    fi

    run_compose down -v --remove-orphans || true
    exit "$status"
}

run_compose config --quiet
docker info >/dev/null

trap cleanup EXIT

run_compose build api quality web
run_compose up -d --wait --wait-timeout 180 api worker web

run_compose run --rm quality pytest -q
run_compose run --rm quality python -m scripts.http_smoke
run_compose run -T --rm quality python -m scripts.mcp_check

if [ "${AXI_CONTAINER_BROWSER:-0}" = 1 ]; then
    address=$(run_compose port web 3000)
    export AXI_WEB_ORIGIN="http://$address"
    run_compose run -T --rm -e AXI_SMOKE_BASE=http://api:8000 quality python -m scripts.seed_browser | python3 -m scripts.browser_accept
fi
