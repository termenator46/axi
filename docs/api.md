# API walkthrough

[OpenAPI schema](openapi.json) describes request types, auth headers, cookie security and responses. The running app serves the same schema at /openapi.json and Swagger at /docs. All examples use synthetic data.

| Operation | Contract |
|---|---|
| POST /v1/auth/login | Send JSON login and password with X-AXI-Client set to 1. Retain the HttpOnly cookie and the returned CSRF token. |
| GET /v1/me | List current tenant memberships. Select the tenant ID in the path. |
| POST /v1/tenants/{tenant}/runs | Provide the session, X-CSRF-Token and Idempotency-Key. A new run returns 202. An identical replay returns 200 and the same ID. A changed body with the same key returns 409. |
| GET …/runs/{run} and …/events | Read an owned run or use tenant admin privileges. Event cursor after is exclusive. |
| GET …/runs/{run}/stream | Server-sent events with sequence IDs. Send Last-Event-ID on reconnect. The server rechecks session and membership while streaming. |
| GET …/runs/{run}/report | Return the persisted evidence and observations. A pending report returns 409. |
| POST …/runs/{run}/cancel | Cancel a nonterminal run. A terminal run returns 409. |
| GET …/approvals · POST …/approvals/{run} | Review an exact pending payload. Send approve and payload_hash. A stale hash, duplicate decision or self-approval is rejected. |
| POST …/documents · GET …/search | Upload text, Markdown or JSONL using the Document schema. Search by q and collection, optionally version. |
| POST …/evaluations/{run} | Execute the matched deterministic baseline for a completed handbook run. |
| POST /v1/auth/logout | Send session and CSRF proof to revoke access. |

Ellipses mean /v1/tenants/{tenant}. All modifying authenticated routes require a valid CSRF header. Additional read APIs expose runs, documents, audit, statistics, configuration and benchmark history. Errors return a stable code and request ID. An empty run history and a pending report are different states.
