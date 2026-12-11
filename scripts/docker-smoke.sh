#!/bin/sh
set -eu
# Only this invocation's uniquely named project and volumes are removed.
project="axi-smoke-$(date +%s)-$$"
export AXI_API_PORT=0
run_compose() { docker compose --project-name "$project" --profile quality "$@"; }
run_compose config --quiet
docker info >/dev/null
trap 'run_compose down -v --remove-orphans' EXIT
run_compose build api quality
run_compose up -d --wait --wait-timeout 150 api worker
run_compose run --rm quality pytest -q
run_compose run --rm quality python -m scripts.http_smoke
