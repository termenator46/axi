"""Run a fixed synthetic suite through the authenticated API and actual Ollama worker."""

import json
import os
import platform
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from packages.agents.runtime import fingerprint
from packages.providers.contracts import Plan, Usage
from packages.tools.gateway import validate_report
from scripts.release_probe import Probe

# Keep names and facts fixed before observing the model's retrieval results.
CASES = {
    "payment": (
        "integration",
        "Reconcile DEMO-42: compare payment transaction, webhook and API snapshot times. Does this prove a delivery failure?",
        "DEMO-42 delivery log",
        "09:59 UTC transaction DEMO-42 accepted. The 10:00 pending webhook and 10:02 settled payment API snapshot refer to different instants. No webhook delivery receipt was retained. Obtain receiver logs before attributing a delivery fault.",
    ),
    "infrastructure": (
        "incident",
        "Investigate gateway timeouts. Compare p95 latency, the upstream dependency and the change log. Identify a hypothesis and the next check.",
        "Gateway incident log",
        "09:06 UTC gateway log: upstream inventory timed out after 500 ms. Its observed p95 was 840 ms. A shorter timeout is a plausible contributor. Verify the dependency trace and compare a canary before rollback.",
    ),
    "release": (
        "research",
        "Assess release RC-17 risk from the change record, regression results and release checklist. Should we promote?",
        "RC-17 release evidence",
        "RC-17 changes cache invalidation. Regression log: 47 tests passed, one stale-read test failed. Release policy requires all critical tests to pass. Hold promotion pending a fix and a clean rerun.",
    ),
}
DISTRACTORS = {
    "Access policy": "Warehouse access requires a visitor badge.",
    "Sensor calibration": "Calibrate the temperature sensor weekly.",
    "Archive retention": "Retain synthetic archives for fourteen days.",
}


def approve(probe, rid):
    with httpx.Client(base_url=probe.base, trust_env=False) as c:
        login, pw = probe.accounts["approver"]
        r = c.post(
            "/v1/auth/login", json={"login": login, "password": pw}, headers={"X-AXI-Client": "1"}
        ).raise_for_status()
        path = probe.root + "/approvals"
        pending = next(a for a in c.get(path).raise_for_status().json() if a["run_id"] == rid)
        assert fingerprint(pending["report"]) == pending["payload_hash"]
        c.post(
            path + "/" + rid,
            json={"approve": True, "payload_hash": pending["payload_hash"]},
            headers={"X-CSRF-Token": r.json()["csrf_token"]},
        ).raise_for_status()


def evaluate(probe, name, repeat, out, capture):
    scenario, objective, title, _ = CASES[name]
    started = time.monotonic()
    review = name == "release"
    rid = probe.run(objective, scenario, "ollama", review, collection="lab")
    path = probe.root + "/runs/" + rid
    if review:
        if capture:
            probe.browser(capture=out)
        else:
            approve(probe, rid)
        for _ in range(150):
            if probe.client.get(path).raise_for_status().json()["status"] == "COMPLETED":
                break
            time.sleep(0.1)
    status = probe.client.get(path).raise_for_status().json()["status"]
    assert status == "COMPLETED"
    elapsed = round(time.monotonic() - started, 3)
    events = probe.client.get(path + "/events").raise_for_status().json()
    stages = [e["details"] for e in events if e["kind"] == "stage.completed"]
    results = {s["agent"]: s["result"] for s in stages}
    plan = results["planner"]
    assert plan["provider"] == "ollama" and plan["model"] == os.environ["AXI_OLLAMA_MODEL"]
    Plan(objective=objective, checks=plan["checks"])
    usage = Usage.model_validate(plan["usage"])
    assert usage.input_tokens > 0 and usage.output_tokens > 0
    report = probe.client.get(path + "/report").raise_for_status().json()
    docs = results["research"]["items"]
    evidence = results.get("execution", {}).get("items", []) + docs
    assert results["validation"]["valid"] and report["sources"] == evidence
    tools = [s["tool"] for s in stages if s["tool"]]
    expected = ["search_documents", "generate_report"]
    if not review:
        expected.append("get_test_resource")
    kinds = [e["kind"] for e in events]
    if review:
        assert kinds.count("approval.approved") == kinds.count("report.delivered") == 1
    return {
        "case": name,
        "repeat": repeat,
        "status": status,
        "wall_seconds": elapsed,
        "planner": plan,
        "structured_plan_valid": True,
        "tools": tools,
        "tool_match": sorted(tools) == sorted(expected),
        "gold_title": title,
        "top_1": docs[0]["title"] == title,
        "hit_at_3": title in [d["title"] for d in docs],
        "citations_valid": validate_report(report, evidence),
        "unsupported_observations": sum(
            not any(
                s["source_id"] == o["source_id"] and s["excerpt"] == o["text"] for s in evidence
            )
            for o in report["observations"]
        ),
        "timeline": [
            {
                "seq": e["seq"],
                "event": e["kind"],
                "agent": e["details"].get("agent"),
                "ms": e["details"].get("milliseconds"),
            }
            for e in events
        ],
        "report": report,
    }


def main():
    origin = os.environ["AXI_OLLAMA_ORIGIN"]
    assert urlsplit(origin).hostname in {"localhost", "127.0.0.1", "::1"}
    out = Path(os.environ["AXI_LIVE_OUTPUT"]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    model = os.environ["AXI_OLLAMA_MODEL"]
    with httpx.Client(base_url=origin, trust_env=False) as local:
        info = next(
            m
            for m in local.get("/api/tags").raise_for_status().json()["models"]
            if m["name"] == model
        )
        version = local.get("/api/version").raise_for_status().json()["version"]
    probe = Probe(os.environ["AXI_SMOKE_BASE"], "Evidence lab")
    corpus = {**DISTRACTORS, **{v[2]: v[3] for v in CASES.values()}}
    for title, content in corpus.items():
        probe.client.post(
            probe.root + "/documents",
            headers={"X-CSRF-Token": probe.csrf},
            json={"collection": "lab", "title": title, "content": content},
        ).raise_for_status()
    records = []
    data = {
        "date": datetime.now(UTC).isoformat(),
        "machine": platform.machine(),
        "runtime": "Ollama " + version,
        "model": model,
        "digest": info["digest"],
        "quantization": info["details"]["quantization_level"],
        "corpus": corpus,
        "runs": records,
    }
    for repeat in (1, 2, 3):
        for name in CASES:
            capture = repeat == 3 and os.getenv("AXI_LIVE_CAPTURE") == "1"
            row = evaluate(probe, name, repeat, out, capture)
            records.append(row)
            print(model, name, repeat, row["wall_seconds"], row["top_1"], flush=True)
            (out / "runs.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
