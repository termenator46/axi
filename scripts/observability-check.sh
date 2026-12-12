#!/usr/bin/env bash
# Run a native disposable stack and verify its metrics, traces and provisioned Grafana dashboard.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${OTELCOL_BIN:?Path to otelcol}" "${PROMETHEUS_BIN:?Path to prometheus}" "${GRAFANA_HOME:?Path to Grafana distribution}"
run_dir=$(mktemp -d)
cleanup() {
    for pid in "${collector:-}" "${prom:-}" "${grafana:-}"; do
        if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; fi
    done
    rm -rf "$run_dir"
}
trap cleanup EXIT
cp -R infrastructure/observability/grafana/provisioning "$run_dir/"
sed -i "s|/var/lib/grafana/dashboards|$PWD/infrastructure/observability/grafana/dashboards|" "$run_dir"/provisioning/dashboards/*.y*ml
sed -i 's|http://prometheus:9090|http://127.0.0.1:19090|' "$run_dir"/provisioning/datasources/*.y*ml
cat > "$run_dir/prom.yml" <<'YAML'
global: {scrape_interval: 1s}
scrape_configs:
  - job_name: axi-worker
    static_configs: [{targets: ["127.0.0.1:9101"]}]
YAML
export OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 OTEL_BSP_SCHEDULE_DELAY=500
sed 's/0.0.0.0:4318/127.0.0.1:4318/' infrastructure/observability/collector.yaml > "$run_dir/collector.yml"
"$OTELCOL_BIN" --config="$run_dir/collector.yml" >"$run_dir/collector.log" 2>&1 & collector=$!
"$PROMETHEUS_BIN" --config.file="$run_dir/prom.yml" --web.listen-address=127.0.0.1:19090 --storage.tsdb.path="$run_dir/prom" >"$run_dir/prom.log" 2>&1 & prom=$!
export GF_SERVER_HTTP_ADDR=127.0.0.1 GF_SERVER_HTTP_PORT=13001 GF_PATHS_DATA="$run_dir/data" GF_PATHS_LOGS="$run_dir/logs" GF_PATHS_PROVISIONING="$run_dir/provisioning" GF_PATHS_PLUGINS="$run_dir/plugins"
export GF_AUTH_ANONYMOUS_ENABLED=true GF_AUTH_ANONYMOUS_ORG_ROLE=Viewer GF_ANALYTICS_REPORTING_ENABLED=false GF_ANALYTICS_CHECK_FOR_UPDATES=false GF_SECURITY_DISABLE_INITIAL_ADMIN_CREATION=true GF_PLUGINS_PREINSTALL_DISABLED=true
"$GRAFANA_HOME/bin/grafana" server --homepath "$GRAFANA_HOME" >"$run_dir/grafana.log" 2>&1 & grafana=$!
export AXI_BENCHMARK_OUTPUT="$run_dir/bench.json"
bash scripts/native-check.sh
grep -q '"spans": [1-9]' "$run_dir/collector.log"
.venv/bin/python - <<'PY'
import json
from pathlib import Path
import httpx
with httpx.Client(base_url="http://127.0.0.1:13001",trust_env=False,timeout=10) as c:
    uid=json.loads(next(Path("infrastructure/observability/grafana/dashboards").glob("*.json")).read_text())["uid"]
    dashboard=c.get("/api/dashboards/uid/"+uid).raise_for_status().json()["dashboard"]
    result=c.get("/api/datasources/proxy/uid/axi-prometheus/api/v1/query",params={"query":"max(max_over_time(axi_workflow_seconds_count[5m]))"}).raise_for_status().json()
    assert float(result["data"]["result"][0]["value"][1])>0
    print("Grafana dashboard:",dashboard["title"],"·",len(dashboard["panels"]),"panels. Prometheus returned measured workflow completions. OTLP spans received.")
PY
if [[ -n "${AXI_GRAFANA_CAPTURE:-}" ]]; then
    node apps/web/grafana.mjs
fi
