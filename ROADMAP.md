# Release gates

| Scope | Current delivery | Remaining acceptance |
|---|---|---|
| 1 · Foundation | Working API, Redis, PostgreSQL, migrations and reproducible Compose smoke | Repeat the [successful main smoke](https://github.com/termenator46/axi/actions/runs/48883408289) on each candidate |
| 2–4 · Execution and knowledge | Checkpointed graph, approved delivery, local and HTTP MCP, versioned vector retrieval | Extend the synthetic corpus and measure concurrent load |
| 5–6 · Workspace and evaluation | Authenticated dashboard, browser tests and 30 paired examples | Independent human relevance labels and out-of-domain evaluation |
| 7–9 · Operations and release | Traces, metrics, Grafana provisioning, CI workflow, screenshots, guides and source archive | Review candidate CI, OCI SBOMs and deployment approval |
| 10 · NVIDIA and Kubernetes | NIM adapter, provider probe, Helm chart and migration hook | Licensed NIM endpoint, real cluster rollout and recovery |
| 11 · Apple Silicon | Native Ollama path, accelerator check and Docker Desktop configuration | Physical ARM Mac run and verification of runner-reported device usage |

Production use also requires managed identity, protected ingress, rotation, restore drills, retention and workload-specific SLOs. See SECURITY.md.
