# Architecture decisions

## ADR 001 — PostgreSQL as the durable intake queue

**Accepted.** Posting a run must make its job and history visible together. Separate queue delivery would add an outbox or a distributed transaction. SQLAlchemy executes parameterized PostgreSQL statements in a shared transaction. SKIP LOCKED prevents two workers preparing the same job. Tenant scans cost more as tenant count grows. Reassess with queue age measurements before adding a broker.

## ADR 002 — Tenant membership plus per-run ownership

**Accepted.** Resolve an opaque session, verify current membership and set tenant context inside the same transaction. Enforce owner-or-admin visibility in SQL. Composite foreign keys and forced RLS on five operational tables provide another boundary against mistakes. A global admin token or browser-supplied role would expand the trust boundary. An application account with arbitrary SQL could change its own tenant setting. RLS is defense against accidental cross-tenant queries, not process compromise.

## ADR 003 — Persisted sessions and CSRF proof

**Accepted.** A revocable PostgreSQL row gives immediate logout and current membership checks. Stateless bearer JWTs would require a separate revocation mechanism. Passwords use Argon2id. Cookie tokens and CSRF proofs are generated independently and stored as digests. Redis limits login attempts atomically before password verification. All clients behind a single proxy may share one rate limit. Only trusted ingress should supply a client address in a future deployment.

## ADR 004 — Explicit provider contracts

**Accepted.** Normalize only the features the intake needs. A direct HTTP adapter makes request shape, refusals, unknown usage and retry behavior testable. A universal SDK wrapper could mask differences in strict JSON and tool syntax. Offline contract tests do not establish vendor acceptance of any particular account/model pair. Default retries are zero. Timeout or ambiguous transport failures stop the call.

## ADR 005 — Native evidence alongside container acceptance

**Accepted.** A real PostgreSQL and Redis process isolates application regressions from a container-host limitation. SQLite and an in-memory cache cannot verify PostgreSQL locks, RLS, transactions or Redis throttling. A separate Docker smoke gate checks image builds, startup ordering, credential volumes and networking. Both results are recorded independently.

## ADR 006 — Run lock, PostgreSQL checkpoints and step journal

The release worker uses a session advisory lock per run, replacing the foundation's short claim described in ADR 001. LangGraph's PostgreSQL saver persists graph state across process restarts. The journal can reuse finished work if a checkpoint write follows a committed stage. Holding the claim across execution uses one connection per active run. An external call interrupted before the outcome is recorded fails as ambiguous. A second broker or transactional outbox would add operational complexity to the local deployment.

## ADR 007 — Constrain the graph and MCP surface

Scenario-specific graphs provide a finite set of permitted actions. The supervisor checks required tools before scheduling the branches. MCP discovery and JSON schemas describe the wire interface. API policy handles authorization, time, token and tool budgets. An open-ended model-driven tool router could serve more domains but would increase the verification burden. Extend the tool registry in code with synthetic fixtures and contract tests.

## ADR 008 — Versioned local embeddings

A checksum-pinned ONNX multilingual E5 model keeps retrieval reproducible without paid calls. PostgreSQL stores vectors beside tenant and version metadata. Exact cosine ordering permits a stable small-corpus benchmark. A separate vector service or approximate index adds deployment and recall tradeoffs worth testing at larger scale.

## ADR 009 — Approval is an exact, independent decision

An interrupt pauses the graph. Review binds an independent operator's decision to a payload hash. Delivery and its immutable event use the local database transaction. This supports a restart in the middle of review. SMTP, payment writes and other external destinations are deliberately outside the supported tools.

## ADR 010 — Hardware and provider portability

Ollama supplies a local chat service on Linux and macOS. NIM uses its OpenAI-compatible chat endpoint and an explicitly configured model. Isolated adapters retain each vendor's native usage and response contracts. HTTP fixtures test protocol handling. Physical hardware and model eligibility require separate acceptance. The retired NVIDIA agent toolkit is excluded. The runtime keeps the NIM adapter independent of the orchestrator.

## ADR 011 — Paired evaluation and bounded claims

The same 30 synthetic objectives, source snapshot and deterministic planner run through two execution modes. An in-process baseline makes graph overhead visible. Grounding checks verbatim support. Ragas and DeepEval run offline over recorded evidence. A cloud judge would introduce cost, variation and a new source of evaluation error.
