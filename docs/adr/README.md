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
