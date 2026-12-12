# AXI · Autonomous Execution Intelligence

**An open-source AI engineering workbench for evidence-grounded technical investigations.**

AXI combines structured AI planning, multi-agent orchestration, MCP tools, tenant-scoped evidence retrieval, durable execution and independent approval workflows.

Give AXI a technical question. Follow the execution plan, inspect the records behind each observation and, when delivery is requested, review the exact report before it reaches the local inbox.

[Architecture](ARCHITECTURE.md) · [Quick Start](#quick-start) · [Real Model Validation](#real-model-execution--validation) · [Reproducible Evidence](docs/evidence/live/README.md) · [Security](SECURITY.md)

## Live AI Execution

AXI has been validated with two real local language models through Ollama, combining structured AI planning, LangGraph orchestration, MCP tools, evidence retrieval and controlled report delivery.

| Validation metric | Result |
|---|---:|
| Real AI models tested | 2 |
| Completed investigations | 18/18 |
| Evidence observations matched to source excerpts | 42/42 |
| Backend tests passed | 67 |
| Chromium tests passed | 3/3 |
| Paid inference costs | $0 |

![AXI live Qwen 1.5B execution with real token usage, MCP tools and cited evidence](docs/evidence/live/1.5b/payment.png)

*Live execution using Qwen2.5 1.5B through Ollama, showing actual planner token usage, MCP execution events and source-grounded evidence.*

In the included payment investigation, a callback records **pending at 10:00 UTC**. The API snapshot records **settled at 10:02** for the same synthetic payment. AXI cites both observations and identifies the missing delivery receipt. Two timestamps alone cannot establish a provider fault.

The models generate structured plans. Server-side policy controls tool selection, evidence handling, validation and delivery. Successful workflow completion does not imply that every independent model decision was correct.

## Investigation Workspace

![AXI investigation workspace](docs/images/overview.png)

*Central investigation workspace displaying workflow status, execution history and agent activity.*

The workspace provides investigation management, workflow execution, agent activity, knowledge retrieval, evaluations, audit history and system settings.

## Quick start

Use Docker Engine with Compose v2. The first build downloads the runtime, packages and two checksum-verified embedding assets. All example data is synthetic. Default planning runs locally without a cloud account.

```sh
docker compose up -d --build --wait
docker compose run --rm migrate python -m scripts.demo_accounts
```

Open **http://localhost:3000** and sign in with the operator credentials printed on your terminal.

Choose **New workflow** and enter:

> Compare the callback and API snapshot for DEMO-42.

Open the evidence report and follow its source references. For reviewed delivery, enable the approval option at creation, then sign in separately as the approver.

Swagger runs at **http://localhost:8000/docs**.

Stop the stack with:

```sh
docker compose down
```

This preserves the workspace.

**Acceptance status.** [GitHub Actions on main at f2631e4](https://github.com/termenator46/axi/actions/runs/48883408289) passed Docker smoke after PR #12. Each new revision needs its own green run. Live Kubernetes, cloud inference and Apple Silicon remain open. See the [verification record](docs/verification.md) and [GitHub Actions](https://github.com/termenator46/axi/actions) for revision-specific results.

## Inside the workbench

| Investigation | Evidence | Outcome |
|---|---|---|
| Payment status discrepancy | Synthetic callback, later API snapshot and versioned contract | Cited observations and the delivery-order question |
| Documentation research | Tenant-scoped TXT, Markdown or JSONL passages | Current document version, excerpt and stable source ID |
| Incident analysis | Timeout configuration, latency sample and runbook | Timeline, missing causal evidence and optional reviewed delivery |

The LangGraph worker coordinates structured planning, policy checks, parallel document and API reads, report assembly and validation.

PostgreSQL records the run, events, checkpoints and review decision. Redis supports login throttling and worker heartbeats. The browser reads the same authenticated API as a script.

A deterministic planner provides the reproducible baseline. Ollama can replace the planner locally. OpenAI Responses, Anthropic and NVIDIA NIM have separate wire adapters and offline contract coverage.

## System Observability

AXI includes operational monitoring through OpenTelemetry, Prometheus and Grafana, providing visibility into workflow execution and system behavior.

![AXI system observability and operational metrics in Grafana](docs/evidence/live/grafana.png)

*Grafana monitoring dashboard captured during the native verification process.*

The observability stack supports technical investigation of execution behavior, service health and operational metrics.

See the [verification record](docs/verification.md) and [architecture documentation](ARCHITECTURE.md) for implementation details and validation boundaries.

## Real Model Execution & Validation

Two local Qwen models planned **18 completed investigations** through Ollama 0.13.3 on a Linux x86-64 CPU.

Each model ran the same payment, gateway timeout and release review tasks three times. The planner's first check contributes to the retrieval query. LangGraph applies server policy, invokes MCP tools and builds a report from exact excerpts. The graph controls tool selection and delivery.

| Model · Q4_K_M | Completed | Gold document first | Valid reports | Planner tokens in / out | Median workflow | Separate reader decisions |
|---|---:|---:|---:|---:|---:|---:|
| [qwen2.5:0.5b](docs/evidence/live/0.5b/runs.json) | 9/9 | 9/9 | 9/9 | 633 / 1,113 | 2.942 s | 3/9 |
| [qwen2.5:1.5b](docs/evidence/live/1.5b/runs.json) | 9/9 | 9/9 | 9/9 | 633 / 921 | 6.870 s | 6/9 |

### Model limitations and observed failures

When asked separately to choose a decision from retrieved evidence, both models incorrectly attributed the payment discrepancy to a delivery failure.

The smaller model also recommended promotion despite a failing release test. These outputs stayed outside the workflow.

The 42 observations in the delivered or displayed reports all matched their cited excerpts. Exact copying cannot establish causality.

These experiments distinguish model-generated planning and independent reader decisions from server-controlled execution and evidence-grounded report assembly.

### Execution evidence

Inspect the recorded screenshots and engineering evidence:

- [Independent approval and review](docs/evidence/live/1.5b/approval.png)
- [Infrastructure incident timeline](docs/evidence/live/0.5b/infrastructure.png)
- [Release investigation report](docs/evidence/live/1.5b/release.png)
- [Model comparison](docs/evidence/live/comparison.png)
- [Additional investigation example](docs/images/execution.png)

### AI provider integration status

| Integration | Implemented | Contract Tested | Execution status |
|---|---|---|---|
| Ollama · Qwen2.5 0.5B and 1.5B | Yes | Yes | Live Execution Verified · CPU planning |
| OpenAI Responses | Yes | Yes | Not Yet Verified · remote inference |
| Anthropic Messages | Yes | Yes | Not Yet Verified · remote inference |
| NVIDIA NIM | Yes | Yes | Not Yet Verified · catalog discovery only |
| Apple Silicon | Native Ollama path, no dedicated MLX adapter | No hardware validation | Not Yet Verified |

### Reproducibility

[Reproduce the experiment and inspect raw results](docs/evidence/live/README.md).

The sample contains three distinct synthetic objectives. Timing includes worker polling, review and browser capture. No paid inference was used.

The [30-case retrieval benchmark](benchmarks/README.md) is a separate evaluation.

## Explore

| Need | Entry point |
|---|---|
| Run, operate or reproduce | [Quick start](docs/quick-start.md) · [Verification](docs/verification.md) · [Deployment and hardware](docs/deployment.md) |
| Understand the implementation | [Architecture](ARCHITECTURE.md) · [Decision records](docs/adr/README.md) · [Security](SECURITY.md) |
| Use the API | [API guide](docs/api.md) · [OpenAPI JSON](docs/openapi.json) · [Example requests](examples) |
| Check the numbers | [Paired benchmark](benchmarks/README.md) · [Raw observations](benchmarks/measured-v1.json) |
| Contribute or publish | [Contributing](CONTRIBUTING.md) · [Changes](CHANGELOG.md) · [Publication guide](docs/release/github-publication.md) |

## License

Original project code is distributed under [Apache-2.0](LICENSE).

Third-party packages, service images and optional model weights retain their own terms. See [third-party notices](docs/compliance/README.md).
