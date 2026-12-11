# Security model

AXI is intended for a private engineering lab using synthetic data. The two published application ports bind to loopback. The optional Grafana and Prometheus endpoints also bind to loopback. Treat the Docker host, deployment configuration, operator account and model service as trusted.

| Role | Server-enforced permissions |
|---|---|
| Viewer | Read owned runs, joined-tenant collections and tenant configuration. |
| Operator | Create, cancel and evaluate owned investigations. Ingest synthetic documents into writable tenant collections. |
| Approver | Inspect pending reports in the tenant, verify their payload hash and approve or deny delivery. |
| Admin | Operate across runs within the tenant and review work created by someone else. |

Opaque sessions and CSRF proofs are generated independently and stored as digests. Passwords use Argon2id. Login requires a custom header and JSON, rotates an existing session and is throttled through Redis. Mutations need the CSRF header. Logout revokes the stored session. Cookies use HttpOnly and SameSite=Strict. Enable TLS, AXI_ENVIRONMENT=production and AXI_COOKIE_SECURE=true on an external deployment. The local HTTP example uses cookies without Secure.

The API resolves membership on every request. Most run reads require ownership or tenant administration. Reviewers see the exact pending report through the reviews API. A reviewer cannot approve their own run. A digest binds the decision to its payload, and a unique delivery record protects replay. Presence of a button in the UI grants no privilege.

The application database role has no DDL, superuser or BYPASSRLS privileges. Forced policies cover tenant records and checkpoint threads. The trusted process sets tenant scope after verifying membership. A compromised runtime role could set its own database context. An application-level inbox and a database journal provide replay protection inside this deployment. External irreversible operations would require their own idempotency protocol.

Tool names and arguments are schema-checked. Tenant, destination and scope come from server configuration. A remote MCP record source requires a service credential and an expected schema digest. Document text and model output are untrusted. A report can cite a false or outdated source faithfully. Select trusted material and inspect its version. The handbook collection is write-protected at the public API.

Secrets belong in deployment secret stores. Compose generates random database and Redis credentials locally. Keep the credential and data volumes together, protect terminal provisioning output, and keep provider keys out of Git. Shared runtime database credentials, body-size enforcement at ingress, tenant quotas, SSO, automated session cleanup and network egress restrictions need deployment-specific hardening. Disable anonymous metrics/dashboard access outside a trusted network. The supplied collector uses a debug exporter.

For sensitive reports, contact the maintainer privately through the channel used to obtain the repository. After publication enable GitHub private vulnerability reporting. Include the version, observed impact and redacted synthetic evidence.
