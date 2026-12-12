# Local model evidence · 12 December 2026

The native harness used Linux x86-64 CPU, Ollama 0.13.3, Q4_K_M weights, PostgreSQL 16.2, pgvector 0.8.2, Redis 8.2.3 and checksum-pinned multilingual-e5-small embeddings. Both model tags are mutable. Check the full manifest digests in the run headers before comparing another installation.

| Record | 0.5B | 1.5B |
|---|---|---|
| Model, digest, corpus, plans, events and reports | [runs.json](0.5b/runs.json) | [runs.json](1.5b/runs.json) |
| Independent structured answers | [reader.json](0.5b/reader.json) | [reader.json](1.5b/reader.json) |
| Payment | [Workflow](0.5b/payment.png) · [MCP timeline](0.5b/timeline.png) · [Citations](0.5b/citations.png) | [Workflow](1.5b/payment.png) · [MCP timeline](1.5b/timeline.png) · [Citations](1.5b/citations.png) |
| Gateway | [Investigation](0.5b/infrastructure.png) | [Investigation](1.5b/infrastructure.png) |
| Release | [Approval](0.5b/approval.png) · [Report](0.5b/release.png) | [Approval](1.5b/approval.png) · [Report](1.5b/release.png) |

[Computed comparison](comparison.html) · [Chromium capture of the comparison](comparison.png) · [Selected native and HTTP MCP output](native.txt) · [Grafana](grafana.png)

## Experiment

An authenticated operator requests an Ollama plan through the API. Each workspace has a fresh six-document collection with three unrelated passages. The first model check augments the objective for vector search. Policy fixes the allowed tasks. MCP sessions perform search and report generation, plus a read of the registered synthetic HTTP resource on the payment and gateway paths. A separate HTTP MCP test covers authentication, discovery and schema drift. The main graph does not delegate arbitrary tool choice to the model.

| Task | Evidence and decision criterion |
|---|---|
| Payment | An accepted transaction at 09:59, a pending callback at 10:00 and a settled snapshot at 10:02 UTC do not prove a delivery fault. Request a receipt or receiver logs. |
| Gateway | The timeout fell from 2,000 to 500 ms. Upstream p95 reached 840 ms and a timeout followed. Inspect traces and compare a canary before attributing causality. |
| Release | RC-17 changed cache invalidation. One stale-read regression failed alongside 47 passes in the synthetic fixture. Hold promotion and repeat the test after a fix. Approval authorizes delivery of the report only. |

Three repetitions per objective test repeatability on fixed inputs. Each model produced nine validated plans, nine completed runs, 24 expected tool completions and three approvals followed by one delivery each. A distinct reviewer account exercised the approval gate through the API twice and Chromium once per model. Automation drove the account. No person judged the recommendations.

Scores use the following definitions.

- Top-1 and hit@3 compare the predeclared document title against the research results. Both scores were 9/9 in both arms. Six short passages make this an easy retrieval task.
- A valid report has observations whose source IDs and text match the actual tool excerpts. All 21 observations per arm matched. This test does not score planning suggestions, causal inference or free-form hallucinations.
- Tool match compares completed tool names with multiplicity, independent of parallel ordering. The graph routes the tools. All six release runs recorded exactly one approval and delivery.
- Wall time includes API polling, model loading, review and final browser capture. The two arms ran separately. These measurements are unsuitable for ranking hardware or estimating production latency.
- The runs contain no failed stages. Retry behavior was tested separately. The native suite checks the live Redis key and expiry. Injected connection and timeout errors exercise backoff, budget reset and exhaustion. A separate interrupted workflow resumed after restarting PostgreSQL, API and worker. The suite also covers owner and tenant isolation, session revocation, role changes, CSRF and idempotency.

## Independent reader

After completion, a second local inference chooses one of three decisions and one source title from each report. JSON Schema constrains output. The scoring key stays outside the prompt. All 18 answers fit the schema. The models saw the same tasks, corpus, choices and limits. Lower-ranked evidence varied with the generated plan. These answers cannot modify a report.

| Model | Payment | Gateway | Release | Correct decision | Gold source | Reader tokens in / out |
|---|---:|---:|---:|---:|---:|---:|
| qwen2.5:0.5b | 0/3 | 3/3 | 0/3 | 3/9 | 9/9 | 2,733 / 183 |
| qwen2.5:1.5b | 0/3 | 3/3 | 3/3 | 6/9 | 6/9 | 2,706 / 150 |

Both readers incorrectly declared a delivery failure. The larger model even selected the gateway log on the payment task. The smaller one recommended immediate promotion. Nine wrong decisions across repeated inputs are a reason to keep consequential decisions under review. Three objectives do not support claims about relative model quality.

**Matched context control.** The 1.5B [fixed-context replay](1.5b/reader-fixed.json) used the exact 0.5B excerpts, order, prompt and decision choices. Gold-source selection rose to 9/9, while decision accuracy remained 6/9. The replay is excluded from the headline workflow and reader totals.

**Tool choice beyond the graph.** In a separate constrained payment probe, [0.5B](0.5b/dialog.json) proposed the correct resource, completed an authenticated HTTP MCP read and quoted the later snapshot. [1.5B](1.5b/dialog.json) chose the incident resource. The [guard rejected it](1.5b/dialog-error.txt) before the read. Repeating with structured failure logging reproduced the same error and nonzero exit. Neither a schema nor correct tool naming guarantees relevant arguments.

## Independent reproduction

Use an unprivileged Linux account, Python 3.12, uv, Node 24, curl, PostgreSQL 16 with pgvector installed, Redis 8 and a local Ollama service. Start Ollama with cloud features disabled and one parallel slot. Download the weights under their respective licenses. Reserve port 9101 and keep all services on loopback. The runner creates and drops its own temporary database and cache. Run from the repository root with shell error checking enabled.

```bash
set -e
uv sync --locked
.venv/bin/python -m packages.knowledge.assets
(cd apps/web && npm ci && npm run build && npx playwright install chromium)
export PG_BIN="$(pg_config --bindir)" REDIS_BIN="$(command -v redis-server)"
export AXI_OLLAMA_ORIGIN=http://127.0.0.1:11434 AXI_ENABLED_PROVIDERS=demo,ollama
export AXI_WORKER_POLL_SECONDS=0.15 AXI_LIVE_CAPTURE=1
export NEXT_TELEMETRY_DISABLED=1 DO_NOT_TRACK=1
out="$(mktemp -d)"
echo "$out"
for size in 0.5b 1.5b
do
  export AXI_OLLAMA_MODEL="qwen2.5:$size" AXI_LIVE_OUTPUT="$out/$size"
  ollama pull "$AXI_OLLAMA_MODEL"
  bash scripts/native-check.sh
  .venv/bin/python -m scripts.evidence_review
done
node apps/web/compare.mjs "$out"
.venv/bin/python -m scripts.evidence_review --reference "$out/0.5b/runs.json"
unset AXI_LIVE_OUTPUT AXI_LIVE_CAPTURE
.venv/bin/python -m scripts.mcp_check
AXI_BROWSER_TEST=1 bash scripts/native-check.sh
```

For an offline check of the committed records, install the browser dependencies and run `node apps/web/compare.mjs`. The script verifies pairing, usage, sources, observations, tool sets, approval counts and reader labels before rendering HTML and capturing it in Chromium. Set AXI_CHROMIUM to use an existing compatible executable. Use `AXI_OLLAMA_MODEL=qwen2.5:0.5b .venv/bin/python -m scripts.local_dialog` for the separate payment tool proposal and change the tag for 1.5B.

For monitoring, follow the [native service prerequisites](../../verification.md) and run `AXI_LOCAL_MODEL_TEST=1 AXI_GRAFANA_CAPTURE="$out/grafana.png" bash scripts/observability-check.sh`. The dashboard reflects a separate acceptance session with the 30-case baseline, one local model probe and browser tests. An extra local graph probe [timed out](timeout.txt) during concurrent model evaluation. A separate run with the same timeout succeeded (57 input and 116 output tokens). Contention is plausible but unproven. No timeout or retry limit was raised. Empty error series are shown as Grafana returned them.

## Scope and cost

No paid inference or infrastructure was used. Token counts are provider-reported. Hardware, power and developer time are excluded. The stored records omit accounts, sessions, credentials and environment dumps. Screenshots show synthetic records and random identifiers. Preliminary interrupted captures were excluded. The completed suite includes every repetition, including incorrect decisions.

OpenAI Responses and Anthropic Messages were exercised through offline transports. NVIDIA's public [model catalog snapshot](nim-catalog.json) contained 33 IDs, including non-chat services. The configured default `meta/llama-3.3-70b-instruct` was absent from this response. Confirm entitlement and schema/tool support, then set AXI_NIM_MODEL for the target deployment. [NIM API reference](https://docs.nvidia.com/nim/large-language-models/reference/api-reference) covers model discovery and chat completions. No authenticated chat request was made to a hosted provider. Neither GPU nor Apple Silicon was tested.

[Actions screenshot](actions-main.png) and [run 48883408289](https://github.com/termenator46/axi/actions/runs/48883408289) cover main at f2631e4 after PR #12. The native host rejected Docker socket access at the preflight. Repeat `AXI_CONTAINER_BROWSER=1 bash scripts/docker-smoke.sh` on Docker Engine and require successful checks on the proposed revision.
