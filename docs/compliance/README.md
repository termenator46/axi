# Third-party components

The repository distributes AXI source under Apache-2.0. No third-party model weights, hosted secrets or service binaries ship in the source archive. Python and web dependency inventories are provided in CycloneDX JSON. Build-time resolved licenses and original notices remain with their respective packages. Review the inventories and service terms before redistributing binary images.

| Component | Source or notice |
|---|---|
| PostgreSQL and pgvector | https://www.postgresql.org/about/licence/ · https://github.com/pgvector/pgvector/blob/master/LICENSE |
| Redis 8 service | AXI uses the separately distributed service under its AGPLv3 option. https://redis.io/legal/licenses/ |
| Grafana OSS | Optional monitoring service. https://grafana.com/licensing/ |
| E5 | Quantized multilingual E5 small, downloaded at a fixed revision and checked against SHA-256. https://huggingface.co/Xenova/multilingual-e5-small · https://huggingface.co/intfloat/multilingual-e5-small |
| Local chat model | Downloaded separately by the operator. https://ollama.com/library/qwen2.5:0.5b |
| NVIDIA NIM | The adapter is AXI code. Entitlement, GPU runtime and model-specific terms belong to the selected deployment. https://docs.nvidia.com/nim/ |

Regenerate the runtime inventories using the pinned uv and Node environment:

```sh
uv export --locked --no-dev --format cyclonedx1.5 -o docs/compliance/python.cdx.json
(cd apps/web && npm sbom --sbom-format=cyclonedx --package-lock-only --omit=dev) > docs/compliance/web.cdx.json
```

The CI workflow generates separate backend and web OCI inventories after successful container builds. They are pending the first Docker-capable run.
