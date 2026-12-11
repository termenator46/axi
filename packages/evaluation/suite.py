"""Paired deterministic baseline on the same corpus, objective, allowed tools and provider."""

from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from packages.agents.policy import Options
from packages.knowledge.store import search
from packages.providers.contracts import Request
from packages.providers.demo import DemoProvider
from packages.tools.gateway import call_tool, validate_report

DATASET = "axi-evidence-v1"
GOLD = {
    "research": "Callback delivery policy",
    "integration": "Payment status contract",
    "incident": "Timeout incident runbook",
}
QUESTIONS = {
    "research": [
        "How many callback retries follow the initial attempt?",
        "Check our callback redelivery policy.",
        "Find the current retry allowance for callback delivery.",
        "What does the handbook say about retrying a callback?",
        "Verify the count of callback delivery retries.",
        "Research initial attempts versus subsequent retries.",
        "Identify the source for callback retry limits.",
        "Which event time does the callback receipt record?",
        "Summarize the callback retry rule with a reference.",
        "Locate the policy governing repeated callback delivery.",
    ],
    "integration": [
        "Compare the pending callback and settled snapshot for DEMO-42.",
        "Investigate the difference in payment status at 10:00 and 10:02.",
        "Does a later payment snapshot establish a callback defect?",
        "Correlate both observations of payment DEMO-42.",
        "Identify which payment status appeared first.",
        "Explain the synthetic payment status discrepancy.",
        "Find evidence for both payment observations.",
        "What information is missing before blaming delivery order?",
        "Compare event time and observation time for this payment.",
        "Build a cited timeline of the callback and API snapshot.",
    ],
    "incident": [
        "Investigate upstream timeouts after a configuration change.",
        "Compare the new gateway timeout with p95 latency.",
        "Which change preceded the latency observation?",
        "Build a synthetic incident timeline.",
        "Locate evidence for a timeout hypothesis.",
        "Assess causality in the latency incident.",
        "What would confirm the upstream timeout explanation?",
        "Review the monitoring data and timeout change.",
        "Find the incident runbook and correlate the two records.",
        "Report the gateway observations with source references.",
    ],
}


def scores(report: dict[str, Any], scenario: str) -> dict[str, Any]:
    evidence = report["sources"]
    ranked = [e["title"] for e in evidence if not e["source_id"].startswith("fixture:")]
    return {
        "retrieved_titles": ranked,
        "gold_titles": [GOLD[scenario]],
        "hit_at_3": GOLD[scenario] in ranked[:3],
        "top_1": ranked[:1] == [GOLD[scenario]],
        "grounded": validate_report(report, evidence),
        "observations": len(report["observations"]),
    }


async def paired(
    db: AsyncSession,
    tenant: UUID,
    objective: str,
    options: Options,
    report: dict[str, Any],
    graph_ms: float,
    tool_names: list[str],
) -> dict[str, Any]:
    start = perf_counter()
    planner = await DemoProvider().plan(Request(objective=objective))
    assert planner.plan is not None
    search_args = {"query": objective + " " + planner.plan.checks[0][:160]}
    called: list[str] = []

    async def observe(name: str, args: dict[str, Any], **kwargs: Any) -> Any:
        value = await call_tool(name, args, **kwargs)
        called.append(name)
        return value

    docs = await observe("search_documents", search_args, options=options, db=db, tenant=tenant)
    api = (
        await observe(
            "get_test_resource", {"record": options.scenario}, options=options, db=db, tenant=tenant
        )
        if options.scenario != "research"
        else []
    )
    single = await observe(
        "generate_report",
        {"objective": objective, "evidence": api + docs},
        options=options,
        db=db,
        tenant=tenant,
    )
    expected = {"search_documents", "generate_report"} | (
        {"get_test_resource"} if options.scenario != "research" else set()
    )
    elapsed_ms = (perf_counter() - start) * 1000
    ranked_five = await search(db, tenant, options.collection, search_args["query"], 5)
    relevant = set(
        (
            await db.execute(
                text(
                    "SELECT id::text FROM passages WHERE tenant_id=:tenant AND collection=:collection AND title=:title AND is_current"
                ),
                {
                    "tenant": tenant,
                    "collection": options.collection,
                    "title": GOLD[options.scenario],
                },
            )
        ).scalars()
    )
    if not relevant:
        raise ValueError("Benchmark corpus is missing the gold source")
    retrieved = [row["source_id"] for row in ranked_five]
    return {
        "dataset": DATASET,
        "scenario": options.scenario,
        "objective": objective,
        "provider": "demo",
        "retrieval_at_5": {
            "gold_chunk_ids": sorted(relevant),
            "retrieved_chunk_ids": retrieved,
            "recall": len(relevant.intersection(retrieved)) / len(relevant),
        },
        "single": {
            "elapsed_ms": round(elapsed_ms, 2),
            **scores(single, options.scenario),
            "tools": called,
            "tool_selection": set(called) == expected,
            "tool_calls": len(called),
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_usd": 0,
        },
        "graph": {
            "elapsed_ms": round(graph_ms, 2),
            **scores(report, options.scenario),
            "tools": tool_names,
            "tool_selection": set(tool_names) == expected,
            "tool_calls": len(tool_names),
            "input_tokens": 0,
            "output_tokens": 0,
            "estimated_usd": 0,
        },
    }
