# Verification record · 2026-12-11

## Executed

| Gate | Environment and outcome |
|---|---|
| Dependency resolution | CPython 3.12.16, uv 0.13.13, frozen Python lock and npm lock. Native package build produced an sdist and wheel. |
| Static checks | Ruff lint and formatting passed. Strict mypy passed over 17 application/provider Python files. |
| Backend suite | 36 pytest cases passed, none skipped. Real PostgreSQL 16.2 with pgvector 0.8.2 and Redis 8.2.3. The API used a non-superuser role, password-authenticated over loopback. |
| Provider/config subset | 17 parameterized cases passed. OpenAI requests were intercepted only at the HTTP transport boundary. Paths, body, strict schema, proposed calls, refusals, malformed output, retry, timeout and usage were checked. |
| Database and API | Empty upgrade, downgrade and re-upgrade. Role enforcement, revocation, RLS, ownership, session expiry, CSRF, throttling, dependency failure, rollback, pagination, optional tenant admin reads and identity-scoped replays. |
| Concurrency | Eight concurrent submissions with the same body and key returned one 202 and seven 200 responses with one run ID. Changed content returned 409. Independent callers can reuse a key. |
| Runtime smoke | Independent Uvicorn and worker processes completed readiness, login, creation, replay, prepared event, logout and revoked access over TCP. A PostgreSQL restart preserved event identities and order. |
| Web | Node 24.24.0, npm ci, Next.js production build and TypeScript check passed. This is a local reference page. |
| Dependency audit | pip-audit checked 36 pinned Python runtime dependencies and returned zero known advisories. npm audit reported zero findings for the frontend lock. These are point-in-time package checks. |
| Container definitions | Docker CLI 28.5.2 and Compose v2.39.4 validated compose.yaml including the quality profile. Image index digests were obtained for the four remote images. |

## Open acceptance gate

The Docker smoke script exited 1 at the daemon preflight. This host has no usable engine socket (operation not permitted). Container build, named-volume bootstrap, readiness and network routing still require a Docker host. The native run covers the application and service protocols, but cannot establish image behavior. The GitHub Actions workflow is present. There has been no remote CI run or repository publication.

```sh
bash scripts/docker-smoke.sh
```

Acceptance requires exit 0 with the backend tests and HTTP smoke passing inside the Compose project. For native reproduction, follow README.md and run scripts/native-check.sh. The script starts disposable password-protected services, prints their versions and removes its own temporary directory on exit.

## Changes made during verification

- Switched the native PostgreSQL test launcher to TCP. This environment rejects the Unix socket that initdb's default server startup tried to create.
- Replaced the initial local pgvector and Redis service binaries with pgvector 0.8.2 and Redis 8.2.3 to exercise the proposed versions.
- Added the httpx2 development dependency used by the installed Starlette TestClient. The earlier test run emitted a deprecation warning. Production HTTP calls use HTTPX 0.28.
- Included the synthetic example in the quality Docker target after checking which files the API tests open.
- Captured cookie authentication and CSRF headers in OpenAPI and covered the published contract with a regression test.

## External contracts

[OpenAI Responses function calling](https://developers.openai.com/api/docs/guides/function-calling) and [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) define the wire format. The adapter performs no paid call in the test suite. A live response, model eligibility, real usage and provider cost remain unverified.

Session controls were reviewed against the [OWASP Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html). The PostgreSQL design uses [row security policies](https://www.postgresql.org/docs/16/ddl-rowsecurity.html). The current integration surface for NVIDIA is [NIM](https://docs.nvidia.com/nim/large-language-models/latest/api-reference.html). See the [NeMo Agent Toolkit lifecycle notice](https://docs.nvidia.com/nemo/agent-toolkit/latest/) for the deferred toolkit decision.
