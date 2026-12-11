# Delivery roadmap

| Phase | Scope |
|---|---|
| 0 | Approved design, cost assumptions and threat model. |
| 1 | Current source: HTTP intake, storage, permissions, worker baseline and provider contracts. Compose runtime acceptance remains open. |
| 2 | Supervisor, planner, research, execution and validation nodes in LangGraph. Persistent checkpoints, leases, deadlines, cancellation and bounded recovery. |
| 3 | MCP registry, schema and policy enforcement, immutable approval records. |
| 4 | Source ingestion, pgvector retrieval, citations and tenant-aware indexing. |
| 5 | Live Next.js dashboard, SSE replay, agent and knowledge views. |
| 6 | Versioned evaluations, single-agent baseline, DeepEval and Ragas. |
| 7 | OpenTelemetry, Prometheus, Grafana and deployment hardening. |
| 8–9 | Expanded CI, E2E, benchmark artifacts and release packaging. |
| 10 | Optional Helm, Kubernetes and supported NVIDIA extensions. |

OpenAI live validation requires authorization for a billable call. Anthropic and NVIDIA NIM need adapters and provider-specific verification. NVIDIA Agent Toolkit is excluded following the project's end-of-life notice. The independent NIM integration path stays in scope. Each phase requires its documented acceptance decision.
