# Release copy

## GitHub description

Open-source AI engineering workbench for evidence-grounded technical investigations. Checkpointed LangGraph workflows, tenant-scoped RAG, MCP tools, independent approvals and reproducible evaluations. Runs locally without a paid API key.

## GitHub topics

ai-engineering, agentic-ai, langgraph, mcp, rag, fastapi, postgresql, pgvector, ollama, nextjs, opentelemetry, human-in-the-loop, llm-evaluation, nvidia-nim, kubernetes

## Resume project description

**AXI · AI Engineering Platform** | Python, FastAPI, LangGraph, PostgreSQL/pgvector, MCP, Next.js

- Designed and validated an AI-assisted open-source investigation platform that correlates synthetic API events with versioned documentation and produces reports with inspectable source evidence.
- Built a test strategy for tenant isolation, concurrent idempotency and checkpoint recovery. Verified that an interrupted investigation resumes after API, worker and database restarts and delivers one independently approved report.
- Evaluated 30 paired investigations against a deterministic baseline and verified a real local Ollama planner. The published measurements include retrieval misses and execution overhead.

## Portfolio project description

A callback says a payment is pending. Two minutes later the API says it is settled. What can an engineer actually conclude? AXI reconstructs the timeline from synthetic observations, retrieves the relevant contract and cites the exact source behind each claim. A separate reviewer can inspect the result before delivery. The same workbench handles runbook research and incident analysis. The project includes a live dashboard, a restart test, raw benchmark data and explicit acceptance criteria for hardware-specific integrations.

## Demonstration in 90 seconds

1. Sign in as the operator. Create the DEMO-42 investigation and open its timeline.
2. Read both timestamped observations and the missing-evidence question. Open the cited document version.
3. Show one approval-required incident, then sign in as the reviewer to approve the exact report.
4. Open Evaluations and compare retrieval and tool results. Explain the different latency boundaries.
5. If discussing NIM, Kubernetes or Apple Silicon, name the relevant contract or manifest and state the remaining live test.
