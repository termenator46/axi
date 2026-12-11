# Quick start

Install Docker Engine with Compose v2 or Docker Desktop. Have internet access on the first build for images, locked dependencies and the pinned embedding model. Work from the directory containing compose.yaml. Defaults bind the web and API ports to loopback.

```sh
docker compose up -d --build --wait
docker compose ps
curl -f http://localhost:8000/health/ready
docker compose run --rm migrate python -m scripts.demo_accounts
```

Open http://localhost:3000. Save the two randomly generated logins privately. Provisioning creates a fresh synthetic tenant. Sign in as the operator, create an integration investigation and watch the event timeline. The seeded handbook appears on first use. To test human review, request delivery and use the approver account in a second browser profile. Inspect the actual report before approving. The run owner can then see the delivery event.

Use the Knowledge view to upload a synthetic document in a separate collection or query the handbook. Use the Evaluations view on a completed deterministic run to compare its output with a single-pass execution. For scripted input, see the three files under examples. Local API clients can use Python 3.12 with `uv sync --locked` followed by `uv run python -m scripts.submit_example`.

The observable profile adds Prometheus on port 9090 and Grafana on port 3001.

```sh
docker compose -f compose.yaml -f compose.observability.yaml up -d --build
docker compose logs --tail=50 api worker
docker compose -f compose.yaml -f compose.observability.yaml down
```

For the default profile use `docker compose down`. Keep the PostgreSQL, Redis and credential volumes together. The isolated smoke test creates and removes its own project. Native verification, fully independent of Docker, is documented in [verification](verification.md).
