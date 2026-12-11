# Foundation architecture

A single Python codebase exposes two process entry points. FastAPI authenticates requests, applies tenant membership and ownership checks and commits commands. A separate worker borrows the next ready row, runs deterministic intake checks in memory and appends its result in the same transaction. A failure before commit releases the row for another worker.

```mermaid
flowchart TD
  Client["Local API client"] --> API["FastAPI"]
  API --> Auth["Session, membership and CSRF"]
  Auth --> DB[("PostgreSQL")]
  API --> Cache["Redis login limit"]
  Worker["Intake worker"] <--> DB
  Worker --> Demo["Deterministic provider"]
  Worker --> Cache
```

## Storage and consistency

| Table | Purpose and invariant |
|---|---|
| users, tenants, roles, memberships | Unique normalized login, unique tenant name, predefined roles and one role per tenant/user pair. |
| sessions | SHA-256 digests of high-entropy opaque session/CSRF values, user and absolute expiry. Logout deletes the row. |
| provider_configurations | Tenant-scoped name, kind and model identifier. No provider API credential column. |
| workflow_runs | Owner membership and provider configuration are constrained to the same tenant by composite foreign keys. |
| jobs | Unique job per run, pending partial index and transaction-scoped row lock. |
| workflow_events | Composite primary key prevents duplicate per-run sequence numbers. |
| idempotency_records | Unique caller/tenant/key, normalized request fingerprint and a reference to that caller's run. |

A PostgreSQL advisory transaction lock serializes identical caller keys at READ COMMITTED isolation. A replay compares the normalized body after acquiring the lock. The run, job, initial event and replay record commit together. Pgvector is installed and readiness-checked. Embeddings and vector search are future work.

The worker scans tenants, sets a transaction-local tenant context, and selects one waiting job per tenant using FOR UPDATE SKIP LOCKED. Reads and state updates share one transaction with the deterministic provider. This short operation has no external side effects. Slow external calls require separate leases and a reconciliation journal in the next phase. Redis keeps short-lived per-peer login counters and a worker heartbeat. Durable work is discoverable in PostgreSQL even after Redis restarts.

## Provider boundary

The provider protocol accepts an objective and an optional set of server-defined tool schemas. The normalized result carries an optional plan, proposed calls, optional observed usage and optional dollar estimate. OpenAIResponses uses an injected AsyncClient, fixed OpenAI origin, opt-in retries and explicit deadlines. The adapter validates outputs and tool arguments. It returns proposals to its caller without executing tools. Standard-rate estimates use caller-supplied per-million prices. Cache discounts and invoicing adjustments are outside this estimate. Unknown usage remains null.

The workflow endpoint enables only the demo provider. OpenAI is callable from Python and tested with a controlled HTTP transport. Its key is passed as a SecretStr by application code. Anthropic Messages and NVIDIA NIM appear in typed integration descriptors. LangGraph checkpoints and authorized MCP calls start in later phases.

## Module map

- apps/api/axi/config.py, main.py, auth.py and security.py handle settings, HTTP lifecycle, sessions and policy.
- apps/api/axi/runs.py, schemas.py and store.py handle intake contracts and PostgreSQL access.
- apps/api/axi/admin.py provisions a synthetic tenant, a new user and its initial demo configuration.
- apps/worker/main.py prepares queued intakes. packages/providers contains contracts and implementations.
- migrations/, infrastructure/docker/ and compose.yaml configure schema, roles, credentials and services.
- apps/web/ holds the Next.js scaffold. tests/ and scripts/ cover contracts and runnable verification.
