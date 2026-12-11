#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ "$(uname -s)/$(uname -m)" == Darwin/arm64 ]] || { echo "Requires native macOS arm64."; exit 2; }
export AXI_OLLAMA_ORIGIN=http://127.0.0.1:11434 AXI_ENABLED_PROVIDERS=demo,ollama
: "${AXI_OLLAMA_MODEL:=qwen2.5:0.5b}"
export AXI_OLLAMA_MODEL
uv run --locked python -m scripts.provider_probe ollama
uv run --locked python - <<'PY'
import os,httpx
models=httpx.get("http://127.0.0.1:11434/api/ps",trust_env=False,timeout=5).raise_for_status().json()["models"]
row=next(m for m in models if m["name"]==os.environ["AXI_OLLAMA_MODEL"])
print("Runner-reported accelerator memory (bytes):",row["size_vram"])
if row["size_vram"]<=0:raise SystemExit("Inference succeeded; accelerator placement unconfirmed.")
PY
