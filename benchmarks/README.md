# Evidence benchmark v1

Thirty synthetic objectives cover documentation research, payment-status correlation and incident analysis (ten each). The set, expected source title and allowed tool set live in packages/evaluation/suite.py. The corpus is pinned in packages/knowledge/store.py. Each task has one gold source in this tiny corpus. An independent five-passage lookup records its gold and retrieved chunk IDs. Tenant-specific UUIDs change when a fresh tenant is provisioned.

| Measurement | Single pass | Checkpointed graph |
|---|---:|---:|
| Expected source ranked first | 24 / 30 | 24 / 30 |
| Expected source in top three | 29 / 30 | 29 / 30 |
| Exact support for all emitted observations | 30 / 30 | 30 / 30 |
| Expected tool set (DeepEval custom metric) | 30 / 30 | 30 / 30 |
| Median elapsed time in recorded run | 33.17 ms | 175.20 ms |

Separate Recall@5 was 30/30. Ragas context ID recall on the three workflow passages was 0.9667 for both modes. Each tool ran against the same tenant corpus and deterministic provider. The evaluator's single-pass path executes inline, while the graph time includes the queue, transactions and durable checkpoints. Neither latency is a model throughput measure. Exact support does not establish semantic completeness. Synthetic gold labels were authored with the corpus. Generalization, reasoning superiority and production performance have not been demonstrated.

**Reproduce using disposable native services.** Install the prerequisites in docs/verification.md and run:

```sh
AXI_BENCHMARK_OUTPUT=/tmp/axi-paired.json AXI_WORKER_POLL_SECONDS=0.15 \
  PG_BIN="$(pg_config --bindir)" REDIS_BIN="$(command -v redis-server)" bash scripts/native-check.sh
uv sync --locked --project benchmarks/quality
uv run --locked --project benchmarks/quality python benchmarks/quality/score.py /tmp/axi-paired.json /tmp/axi-quality.json
```

Ragas 0.4.4 and DeepEval 4.3.7 run in their own locked environment. Ragas warns that its IDBasedContextRecall export is deprecated for a future 1.0 release. The current pinned reader works offline. Keep a regression reading the same archived data when upgrading. No paid judge and no tokens were used in the deterministic benchmark. Raw samples are in measured-v1.json and offline framework results are in quality-scores.json.
