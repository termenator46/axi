# AXI · Autonomous Execution Intelligence

AXI records technical investigations as tenant-scoped workflows. Its first slice accepts an objective, queues an intake job, prepares deterministic evidence checks and exposes the resulting event history. Start with the synthetic payment example: a callback says pending at 10:00 and a later API snapshot says settled at 10:02. A credible investigation needs both observation times before drawing conclusions.

**Release 0.1.0 · Foundation.** The API and worker have run against PostgreSQL 16, pgvector and Redis 8. The container definition passed Compose validation. Container builds and the Compose smoke run are pending verification on a Docker host. The OpenAI adapter has offline HTTP contract coverage. Live model verification is outstanding.

## Local environment

Use Docker Engine with Compose v2. Select a private development machine. The first build downloads pinned base images and Python packages. Compose generates fresh credentials in named volumes. The API binds to loopback. A GPU and paid provider credentials are unnecessary.

```sh
docker compose up --build -d
docker compose ps
curl --fail http://127.0.0.1:8000/health/ready
docker compose run --rm migrate python -m apps.api.axi.admin --tenant "Synthetic Lab" --login engineer --role operator
```

The provisioning command prompts for a password (12–256 characters) and prints the tenant UUID. Each invocation creates a new login. The ownership credential is mounted only in trusted administration and bootstrap services. Retain the Postgres and credential volumes together. Use `docker compose down` to stop the environment while keeping the data.

Open the [local Swagger UI](http://127.0.0.1:8000/docs). The API also serves `/openapi.json`. For an authenticated walkthrough, run the example from the repository root with Python 3.12 and uv:

```sh
uv sync --locked
uv run --locked python scripts/submit_example.py
```

Enter the UUID and login printed/chosen above. The script prompts for a password, submits the included synthetic objective, repeats it with the same key, reads the worker event and revokes the session. An intake stays in CREATED until the orchestration layer is implemented. The event `intake.prepared` means the checks are ready for an investigator.

## HTTP contract

| Method and path | Input and result |
|---|---|
| GET /health/live, /health/ready | Process liveness, then expected schema revision, installed vector extension and Redis PING. Unavailable dependencies yield 503. |
| POST /v1/auth/login | JSON login/password and X-AXI-Client: 1. Returns an HttpOnly session cookie and a CSRF token. |
| POST /v1/auth/logout | Session cookie and X-CSRF-Token. Revokes the stored session. Returns 204. |
| POST /v1/tenants/{tenant_id}/runs | Session, CSRF, Idempotency-Key and JSON objective with optional provider=demo. First response 202. Identical replay 200. Changed payload 409. |
| GET /v1/tenants/{tenant_id}/runs/{id} | Run owner or tenant admin receives the durable state. Other users receive 404 for private runs. |
| GET /v1/tenants/{tenant_id}/runs/{id}/events | Same visibility. Cursor **after** is exclusive. **limit** accepts 1–100 and defaults to 50. Events are ordered by sequence. |

Errors include an error code and request ID. User input, headers and query strings are excluded from the application access log. Create keys are scoped to tenant and user.

## Development and independent verification

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q tests/test_providers.py
docker compose config --quiet
bash scripts/docker-smoke.sh
```

The Docker smoke script builds the runtime and quality images, starts API and worker in a unique project, runs the full test suite and sends a real HTTP request sequence. It removes only that disposable project and its volumes. The database integration suite creates unique databases, exercises migrations with an owner, and uses the restricted application role for API calls.

**Native alternative on Linux.** Install PostgreSQL 16 including pgvector and Redis 8, then run the following commands as an unprivileged user. Supply absolute paths to your actual binaries. The script creates a disposable password-protected cluster, sends TCP requests and verifies event identity after a PostgreSQL restart.

```sh
uv sync --locked
PG_BIN="$(pg_config --bindir)" REDIS_BIN="$(command -v redis-server)" bash scripts/native-check.sh
```

**Frontend scaffold.** From `apps/web`, use Node 24 and run `npm ci`, `npm run build`, `npm run typecheck` and `npm run dev`. The local landing page links to Swagger on the default API port. The live dashboard is scoped to phase 5.

## Configuration and source

`.env.example` shows Compose overrides. Containers load their database and Redis credentials from read-only volumes. Native runs can supply AXI_DATABASE_URL (postgresql+psycopg) and AXI_REDIS_URL. AXI_COOKIE_SECURE is false for local HTTP. Production-mode configuration requires secure cookies. TLS termination, external identity, network policy and production operations need a separate deployment review.

See [architecture](ARCHITECTURE.md), [decision records](docs/adr/README.md), [security boundaries](SECURITY.md), [verification](docs/verification.md), [roadmap](ROADMAP.md) and [changes](CHANGELOG.md). Original AXI code is distributed under [Apache-2.0](LICENSE). Dependency licenses and model terms remain with their respective authors.
