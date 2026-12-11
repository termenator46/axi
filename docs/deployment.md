# Deployment and hardware acceptance

## Docker and Helm

Start with docs/quick-start.md. For Kubernetes, bring a PostgreSQL 16 database with pgvector 0.8.2 and Redis 8 reachable inside your namespace. Provision a schema owner with migration rights and an axi_app login with NOSUPERUSER and NOBYPASSRLS. The migration owner needs permission to install the vector extension or the DBA must preinstall it. Alembic creates tables and grants the runtime permissions.

Build on the target architecture. For a disposable kind cluster:

```sh
docker build -f infrastructure/docker/Dockerfile -t axi-api:1.0.0 .
docker build -f infrastructure/docker/Dockerfile.web -t axi-web:1.0.0 .
kind load docker-image axi-api:1.0.0 axi-web:1.0.0
helm lint infrastructure/helm/axi
helm template axi infrastructure/helm/axi > /tmp/axi-manifests.yaml
```

Create two local, private env files outside the repository. The runtime file must define AXI_DATABASE_URL with a postgresql+psycopg URL for axi_app and AXI_REDIS_URL with a redis URL and credential. The migration file must define AXI_DATABASE_URL for the owner. For optional provider keys use a third Secret configured through modelSecret. Do not reuse the migration credential in application pods.

```sh
kubectl create namespace axi
kubectl -n axi create secret generic axi-runtime --from-env-file="$RUNTIME_ENV_FILE"
kubectl -n axi create secret generic axi-migration --from-env-file="$MIGRATION_ENV_FILE"
helm upgrade --install axi infrastructure/helm/axi --namespace axi --wait --timeout 10m
kubectl -n axi rollout status deploy/axi-api
kubectl -n axi rollout status deploy/axi-worker
kubectl -n axi port-forward service/axi-web 3000:3000
```

For provisioning, run the same backend image as a private one-off Job using the migration Secret and command python -m scripts.demo_accounts. Retrieve its logs privately and delete the completed Job. The chart includes a pre-install/pre-upgrade migration hook. Verify an upgrade against a backup before targeting data you need to retain. Helm rendering and schema checks were performed locally. A live rollout remains open.

## NVIDIA NIM

Use an existing licensed endpoint that offers /v1/chat/completions and the selected model's JSON-schema mode. A deployment administrator controls AXI_NIM_ORIGIN, AXI_NIM_MODEL and optional AXI_NIM_KEY. Enable demo,nim before provisioning a new workspace. The worker invokes NIM for the structured planning stage. Unsupported model features return a normalized failure. Prices can be supplied as AXI_NIM_INPUT_PER_MILLION and AXI_NIM_OUTPUT_PER_MILLION (USD).

After arranging authorized endpoint access and cost approval, run the independent probe from the repository root with the same configuration:

```sh
AXI_ENABLED_PROVIDERS=demo,nim uv run --locked python -m scripts.provider_probe nim --allow-remote-inference
```

Record the model identifier, runtime image digest, GPU type, input/output tokens and elapsed time. Then start a new workflow selecting nim. Its report and planner events are the application-level acceptance evidence. Live NIM inference and GPU performance are unverified. The repository supplies no NVIDIA weights.

## Apple Silicon and local AI

Install Ollama natively on the ARM Mac and start the service. Install Python 3.12 and uv. Preparing a model requires internet and disk space. The example model is small enough for a basic functional check.

```sh
ollama pull qwen2.5:0.5b
uv sync --locked
bash scripts/apple-silicon-check.sh
```

The check requires Darwin/arm64 and calls the loopback Ollama endpoint. It validates a typed plan and prints the accelerator-memory figure returned by /api/ps. For the dashboard on Docker Desktop, place AXI_ENABLED_PROVIDERS=demo,ollama in the project .env and set AXI_OLLAMA_ORIGIN=http://host.docker.internal:11434. Confirm the native model service is reachable from the worker under your local network policy. Recreate the services and provision a fresh workspace after enabling a provider. Select ollama in the workflow form.

The same local HTTP adapter and an entire planner-backed workflow have run on Linux x86 CPU. The Apple check needs a physical Mac. No MLX, Metal throughput or Apple hardware benchmark is claimed. Paid cloud connectors are disabled in the default stack.

## Optional remote MCP

The default gateway uses the official MCP SDK over in-process streams. To verify a separate server over loopback, run `uv run --locked python -m scripts.mcp_check`. It starts its own synthetic observation service, checks a schema mismatch and reads a real record. For deployment, set AXI_RECORDS_MCP_URL, AXI_RECORDS_MCP_TOKEN and AXI_RECORDS_SCHEMA_SHA256 on the worker. The registry accepts HTTPS or literal loopback HTTP. The remote service factory is packages.tools.registry:remote_app. Keep tokens in a private secret store.
