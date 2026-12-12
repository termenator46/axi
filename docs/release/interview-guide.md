# Technical interview guide

## Two-minute walkthrough

AXI investigates technical discrepancies and shows the evidence behind each observation. In the synthetic payment case, a callback reports a pending payment at 10:00 UTC. An API snapshot shows it settled two minutes later. Both records can be accurate. To establish a delivery failure, we still need a receipt or receiver logs.

The worker retrieves both records and searches a versioned document collection. A local model proposes checks. The server decides which tools may run and verifies the excerpts in the report. If delivery requires approval, a second account must approve that exact report. I used AI-assisted development and can demonstrate the workflow, explain the architecture and reproduce the tests.

## Architecture questions

| Question | Answer |
|---|---|
| What belongs to the backend? | FastAPI authenticates the caller, checks access and commits the request. A separate worker runs the graph, so the original HTTP request can finish before the model responds. |
| Why PostgreSQL and Redis? | PostgreSQL stores runs, jobs, events, graph checkpoints and tenant-scoped vectors. Redis handles short-lived login throttling and worker heartbeats. |
| How do you isolate tenants? | The API checks current membership and run ownership. Database policies restrict rows by tenant and checkpoints by thread. The runtime role cannot bypass row-level security. The application server remains a trusted component. |
| What happens on a double click? | A scoped idempotency key and a payload hash protect creation. PostgreSQL serializes concurrent requests. The same request returns the original run. Reusing the key with a different body returns HTTP 409. |
| Why use a graph? | LangGraph supports parallel evidence collection, checkpoint recovery and approval pauses. A simpler baseline ran faster and achieved the same retrieval scores on the original small benchmark. |
| Can a model approve a report? | No. The server checks the reviewer's role, run owner, state, deadline and report hash. A separate reviewer must approve the captured payload. |
| How do providers differ? | Each adapter converts common model settings into a provider request and normalizes planning results and usage. Unknown prices remain unknown. We ran Ollama locally and tested the cloud adapters through offline transports. |
| What does retrieval quality mean here? | Recall measures whether the expected passage was retrieved. Citation checks compare the observation with the actual source excerpt. A model can quote an accurate passage and still draw the wrong conclusion. |
| What would you test next? | Run container checks on the proposed branch, exercise an authorized NIM deployment, verify Apple Silicon execution and test higher concurrency with a larger, independently labeled corpus. |

## Two failures worth discussing

**Missing evidence.** In the original retrieval benchmark, both the graph and the baseline missed the expected contract in their first three results for “What information is missing before blaming delivery order?” Inspect the [archived rankings](../../benchmarks/measured-v1.json) and test a hybrid lexical and vector search on held-out examples before changing the retrieval depth.

**Incorrect reasoning.** In the [local model evaluation](../evidence/live/README.md), both readers declared a delivery failure without a receipt. The workflow preserved the underlying excerpts and left causality open. Show the [payment report](../evidence/live/1.5b/payment.png) alongside the [independent reader answers](../evidence/live/1.5b/reader.json) to explain why these two checks matter.
