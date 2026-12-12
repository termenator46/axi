# Verification

## 2026-12-12 · Local model validation

[Main after PR #12](https://github.com/termenator46/axi/actions/runs/48883408289) passed hosted release checks, including Docker smoke. The [live evidence record](evidence/live/README.md) documents a separate native run with 67 backend and three browser tests, two actual local planners and the remaining container gate for these changes.

## 2026-12-11 · Historical source candidate

| Gate | Observed result |
|---|---|
| Backend | 53 pytest cases passed on real PostgreSQL 16.2, pgvector 0.8.2 and Redis 8.2.3. Fixtures use an owner for migrations and an unprivileged application role for requests. |
| Isolation and replay | Membership and ownership, session expiry/revocation, CSRF, concurrent duplicate creation, conflicting keys, denied tools, budget exhaustion, cancellation, document versioning and scoped lookup exercised. |
| Recovery and approval | Forced stage retry reused a completed planner result. API, worker and PostgreSQL were stopped with a report at a durable interrupt. The restarted services accepted a different reviewer's decision and committed exactly one inbox delivery. |
| Browser | Next.js production standalone server, Chromium and Playwright. Three scenarios passed: create and inspect a cited report, independently approve another user's report, resume an event stream with Last-Event-ID. |
| Local model | Real Ollama on Linux x86 CPU with qwen2.5:0.5b completed the planning stage of a live workflow. Provider-reported usage in the final graph probe was 57 input and 116 output tokens. |
| MCP | MCP discovery, schema mismatch rejection and a synthetic observation read succeeded against a separate token-protected HTTP server. The default gateway exercised tools through actual SDK sessions. |
| Evaluation | Thirty matched synthetic cases. Top-3 source recall 29/30 and separately measured top-5 recall 30/30. Exact supported observations and expected tools 30/30 in both arms. See benchmarks for definitions. |
| Observability | OTLP/HTTP spans reached Collector 0.128.0. Prometheus 3.5.0 scraped a running worker. Grafana OSS 12.1.0 loaded the eight-panel dashboard and returned a nonzero measured workflow count through its Prometheus data-source proxy. |
| Quality | Ruff checks and formatter, strict mypy (32 runtime modules), ESLint, TypeScript and production web build passed. pip-audit found zero known advisories in the resolved runtime inventory. npm audit returned zero for the web lock. |
| Deployment definitions | Compose v2.39.4 validated combined configuration. Helm lint and template succeeded. Seven rendered Kubernetes resources passed strict schema validation. |
| Open acceptance | Docker Engine socket denied the smoke preflight. Container builds, clean-Compose launch, OCI inventories and live Kubernetes rollout still need a compatible host. No GitHub Actions run, vendor cloud request, NVIDIA GPU or Apple Silicon execution was performed. |

## Reproduce

Backend requires Python 3.12, uv, curl and native PostgreSQL 16 with the vector extension installed plus Redis 8. For the optional browser use Node 24. Run the native checks as an unprivileged user.

```sh
uv sync --locked
uv run --locked python -m packages.knowledge.assets
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
(cd apps/web && npm ci && npm run lint && npm run build && npm run typecheck && npx playwright install chromium)
AXI_BROWSER_TEST=1 PG_BIN="$(pg_config --bindir)" REDIS_BIN="$(command -v redis-server)" bash scripts/native-check.sh
uv run --locked python -m scripts.mcp_check
helm lint infrastructure/helm/axi
helm template axi infrastructure/helm/axi | kubeconform -strict -summary
docker compose -f compose.yaml -f compose.observability.yaml --profile quality config --quiet
AXI_CONTAINER_BROWSER=1 bash scripts/docker-smoke.sh
```

Use AXI_CHROMIUM for an existing compatible Chromium executable. The native runner creates its own password-authenticated cluster in a temporary directory and removes that directory on exit. It binds the worker metrics listener to port 9101. Reserve this port and the ports listed in the observability script before starting. Setting AXI_BENCHMARK_OUTPUT writes observed paired JSON. With a local Ollama instance running, set AXI_ENABLED_PROVIDERS=demo,ollama and AXI_LOCAL_MODEL_TEST=1 to include the local graph.

For complete local observability verification, export PG_BIN, REDIS_BIN, OTELCOL_BIN, PROMETHEUS_BIN and GRAFANA_HOME (the extracted Grafana distribution), then run `bash scripts/observability-check.sh` on Linux. This launches disposable services and queries measured workflow counts via Grafana. The optional Compose overlay itself still requires Docker acceptance.

## What changed during verification

- The standalone Next.js build needs its static assets copied beside the server. The final browser harness exercises the same standalone layout as the web image.
- A document update could leave older policy text eligible for default retrieval. Ingestion now serializes current-version selection per tenant, collection and title. A regression checks both current and archived reads.
- Worker heartbeat handling was moved to a separate task with a per-host key so a long investigation can keep its heartbeat current.
- Approval can race with checkpoint flushing. The worker inspects the committed decision before parking. A restart-and-resume exercise verifies a single delivery.
- A model can select the right payment record while supplying the source title as its observation. The local dialogue probe checks exact evidence and restricts an extractive answer to the actual returned excerpts.
- Checks with mocked cloud HTTP transport verify contract parsing and error behavior. Native tests use actual services for database, Redis, vector inference and local language inference.

The first public CI execution and repeatable deployments on the target hardware remain release-owner acceptance gates. The historical foundation result is archived in history/phase-1.md.

The independent local dialogue harness also obtained a plan, a schema-constrained tool proposal, a real remote MCP read and an exact cited selection from the model. All three calls went to the local service. See [the recorded exchange](evidence/local-ollama.json). Reproduce with a local Ollama process and the downloaded model using `AXI_ENABLED_PROVIDERS=demo,ollama uv run --locked python -m scripts.local_dialog`.

A role-change regression demotes the owner to Viewer while their session remains active. A read still succeeds and the server rejects cancellation. See [native acceptance output](evidence/native-acceptance.txt) and [monitoring acceptance output](evidence/observability.txt). Those independent runs can have different suite counts as regressions were added.

The final application suite and browser suite passed from a new local clone after a locked install and fresh web build. During an earlier verification a concurrent web rebuild removed the standalone server before the browser runner started it; that attempt failed. The clean-clone run performs build and browser acceptance sequentially.
