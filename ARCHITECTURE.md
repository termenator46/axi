# Runtime architecture

A run is an investigation owned by a user inside a tenant. The client chooses an objective, a registered provider and a bounded scenario. Model output can suggest investigation checks. The host selects tools, restricts destinations and decides whether a report may be delivered.

```mermaid
flowchart TD
  UI["Next.js workspace"] --> API["FastAPI · session and policy"]
  Client["API client"] --> API
  API --> DB[("PostgreSQL · runs, events, checkpoints")]
  API --> Redis[("Redis · login limits")]
  Worker["LangGraph worker"] <--> DB
  Worker --> Redis
  Worker --> Model["Configured planner"]
  Worker --> MCP["MCP tool gateway"]
  MCP --> Vectors[("Tenant passages · pgvector")]
  MCP --> Records["Registered synthetic observations"]
```

## Executing one run

1. The API resolves the session, current membership and CSRF proof. A single SQL transaction creates a run, initial event, job and user-scoped idempotency record. A repeated key reuses the result if the normalized request hash matches.
2. A worker obtains a PostgreSQL session advisory lock for the run. The planner produces typed checks. The supervisor derives a scenario-specific task list and checks tool permissions. Each stage records its start and result in the journal.
3. Document retrieval and observation reads can run concurrently. Document research skips the API branch. The report node joins the evidence. The validator requires every stated observation to match an exact source excerpt.
4. A requested delivery parks at a LangGraph interrupt. A different authorized reviewer confirms the hash of the exact report. A resumed worker inserts the report into the local inbox once. Denial cancels it. The API streams ordered events using resumable SSE.
5. A process may exit between commit and checkpoint. The event journal reuses completed stage results. For an external model call with an unknown result, the worker fails closed to avoid repeating a possibly billed request. Workflow deadlines include time spent waiting for review.

```mermaid
flowchart TD
  Plan["Planner"] --> S["Supervisor and budgets"]
  S --> R["Document research"]
  S --> X["Registered observations"]
  R --> J["Compose and validate"]
  X --> J
  J -->|Read only| C["Complete"]
  J -->|Delivery| H["Checkpoint for review"]
  H -->|Approve| I["Write once to local inbox"]
  H -->|Deny or expire| F["Cancel or fail"]
  I --> C
```

## Persistence and retrieval

Identity tables hold users, tenants, roles, memberships and hashed sessions. Run tables hold provider metadata, jobs, ordered events and idempotency records. The second migration adds passages, approval decisions, evaluated results and deliveries. LangGraph stores checkpoint data in its own schema. Foreign keys bind child records to their tenant. Forced row-level policies scope operational tables and graph threads. The owner credential is reserved for migration and provisioning.

Documents are split into overlapping word windows and tagged with a content/chunking version. A per-document transaction lock serializes version activation. The tokenizer truncates at 512 tokens. A quantized multilingual E5 encoder runs locally with ONNX Runtime. Mean pooling, normalization and exact cosine search yield ranked passages in a tenant collection. A historical version can be queried explicitly. Exact search suits a small corpus and provides a reproducible reference for later indexing experiments.

## Operations and boundaries

FastAPI and the worker emit structured events, low-cardinality Prometheus measurements and optional OpenTelemetry spans. Trace context follows the job into the worker. Model cost uses operator-supplied prices where available. Unpriced calls remain unknown. The default dashboards expose durations, tool work, tokens and failure signals. A collector debug exporter demonstrates delivery of traces and retains no searchable trace history.

The supported execution surface contains three evidence tools. Optional network MCP is deployment-configured, credentialed and schema-pinned. Source content is untrusted evidence. The current planner can change investigation checks and retrieval context. Report assertions and side effects remain deterministic. Horizontal scaling, tenancy under a compromised runtime credential and production backup recovery require separate qualification.
