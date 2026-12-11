# AXI · Autonomous Execution Intelligence

**An open-source engineering workbench for evidence-grounded investigations.** Give AXI a technical question. Follow the plan, inspect the records behind each observation and, when delivery is requested, review the exact report before it reaches the local inbox.

In the included payment investigation, a callback records **pending at 10:00 UTC**. The API snapshot records **settled at 10:02** for the same synthetic payment. AXI cites both observations and identifies the missing delivery receipt. Two timestamps alone cannot establish a provider fault.

![AXI investigation workspace populated by real workflow runs](docs/images/overview.png)

## Quick start

Use Docker Engine with Compose v2. The first build downloads the runtime, packages and two checksum-verified embedding assets. All example data is synthetic. Default planning runs locally without a cloud account.

```sh
docker compose up -d --build --wait
docker compose run --rm migrate python -m scripts.demo_accounts
```

Open **http://localhost:3000** and sign in with the operator credentials printed on your terminal. Choose **New workflow** and enter “Compare the callback and API snapshot for DEMO-42.” Open the evidence report and follow its source references. For reviewed delivery, enable the approval option at creation, then sign in separately as the approver. Swagger runs at **http://localhost:8000/docs**. Stop the stack with `docker compose down` to preserve the workspace.

**Acceptance status.** The API, worker, browser flows, retrieval, interrupted review and local Ollama planner have run on Linux. Compose configuration and Helm manifests have been validated. Container startup, a live Kubernetes rollout, NVIDIA NIM service access and Apple Silicon acceleration remain independent acceptance gates. See the [verification record](docs/verification.md).

## Inside the workbench

| Investigation | Evidence | Outcome |
|---|---|---|
| Payment status discrepancy | Synthetic callback, later API snapshot and versioned contract | Cited observations and the delivery-order question |
| Documentation research | Tenant-scoped TXT, Markdown or JSONL passages | Current document version, excerpt and stable source ID |
| Incident analysis | Timeout configuration, latency sample and runbook | Timeline, missing causal evidence and optional reviewed delivery |

![Completed investigation and cited evidence](docs/images/execution.png)

The LangGraph worker coordinates structured planning, policy checks, parallel document and API reads, report assembly and validation. PostgreSQL records the run, events, checkpoints and review decision. Redis supports login throttling and worker heartbeats. The browser reads the same authenticated API as a script. A deterministic planner provides the reproducible baseline. Ollama can replace the planner locally. OpenAI Responses, Anthropic and NVIDIA NIM have separate wire adapters and offline contract coverage.

## Explore

| Need | Entry point |
|---|---|
| Run, operate or reproduce | [Quick start](docs/quick-start.md) · [Verification](docs/verification.md) · [Deployment and hardware](docs/deployment.md) |
| Understand the implementation | [Architecture](ARCHITECTURE.md) · [Decision records](docs/adr/README.md) · [Security](SECURITY.md) |
| Use the API | [API guide](docs/api.md) · [OpenAPI JSON](docs/openapi.json) · [Example requests](examples) |
| Check the numbers | [Paired benchmark](benchmarks/README.md) · [Raw observations](benchmarks/measured-v1.json) |
| Contribute or publish | [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Publication guide](docs/release/github-publication.md) |

Original project code is distributed under [Apache-2.0](LICENSE). Third-party packages, service images and optional model weights retain their own terms. See [third-party notices](docs/compliance/README.md).
