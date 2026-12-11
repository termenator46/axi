# Security boundaries

The local profile serves synthetic input and binds the API to loopback. PostgreSQL, Redis, the administrative service and credentials have no published ports. Restrict Docker host and volume access to trusted operators. Anyone controlling the Docker host can retrieve credentials.

| Role | Current permissions within its tenant |
|---|---|
| viewer | Read own runs and their events. |
| operator | Create and replay own runs. Read own runs and events. |
| approver | Read own runs and events. Approval commands belong to phase 3. |
| admin | Submit as self, read all tenant runs and events. Provisioning is an owner-only local CLI. |

The API/worker role has no DDL, superuser or BYPASSRLS privilege. Session lookup, authentication and tenant discovery use non-RLS identity tables with explicitly granted access. Both processes currently share the same runtime role. Separate worker credentials and secret rotation are items for production hardening. Forced policies cover run data, provider records, idempotency, jobs and events. The service verifies membership before setting tenant scope. User-supplied identifiers confer no privileges.

Opaque tokens have 256 bits of randomness and fixed expiry. Passwords use Argon2id. Mutation requires a CSRF proof. Login requires a custom header and JSON body. Cross-origin access is disabled by default. Local HTTP uses a non-Secure, HttpOnly, SameSite=Strict cookie. Network deployments require TLS, AXI_ENVIRONMENT=production and AXI_COOKIE_SECURE=true. Sign-in rotates an existing session and sign-out revokes it. Expired rows are denied immediately. An expiry/retention maintenance job is outstanding.

Provider errors return stable codes. Logs record request ID, method, route template, status and duration. Keep raw provider bodies, exception dumps, credentials and session cookies out of support reports. Tool definitions in the Python adapter are trusted deployment code. User-provided tool schemas, arbitrary destinations and shell execution are outside the exposed API.

A public deployment needs a reviewed ingress body-size limit, per-tenant quotas, external identity or password recovery, independent backups with restoration tests, retention, TLS and secret rotation. Redis heartbeat currently indicates pool-level availability. One faulty worker can be masked by a healthy replica. The phase-1 database queue is sized for small trusted labs.

Report sensitive issues privately to the repository maintainer through the distribution channel used for your copy. Supply a synthetic reproduction, affected version and redacted logs.
