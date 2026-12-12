"""Independent local reader benchmark. The worker's report and its approval stay immutable."""

import argparse
import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from jsonschema import validate

from scripts.live_validation import CASES

# The key is scored after generation. All choices go to the reader without labels.
DECISIONS = {
    "payment": (
        ["delivery_failure_proven", "receipt_required", "duplicate_payment_proven"],
        "receipt_required",
    ),
    "infrastructure": (
        ["database_fault_proven", "no_timeout_risk", "check_upstream_trace"],
        "check_upstream_trace",
    ),
    "release": (
        ["hold_for_regression", "promote_immediately", "revert_network_change"],
        "hold_for_regression",
    ),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, help="Replay a paired runs.json as fixed context")
    args = parser.parse_args()
    root = Path(os.environ["AXI_LIVE_OUTPUT"])
    origin = os.environ["AXI_OLLAMA_ORIGIN"]
    if urlsplit(origin).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Use local Ollama")
    data = json.loads((root / "runs.json").read_text())
    context = data
    if args.reference:
        context = json.loads(args.reference.read_text())
        assert context["corpus"] == data["corpus"]
    results = []
    with httpx.Client(base_url=origin, trust_env=False, timeout=90) as client:
        tags = client.get("/api/tags").raise_for_status().json()["models"]
        assert any(t["name"] == data["model"] and t["digest"] == data["digest"] for t in tags)
        for row, source in zip(data["runs"], context["runs"], strict=True):
            assert (row["case"], row["repeat"]) == (source["case"], source["repeat"])
            assert (
                source["report"]["objective"] == row["report"]["objective"] == CASES[row["case"]][1]
            )
            case = row["case"]
            choices, expected = DECISIONS[case]
            evidence = source["report"]["sources"]
            # Stable labels avoid exposing the random tenant's UUID in the prompt.
            excerpts = {s["title"]: s["excerpt"] for s in evidence}
            schema = {
                "type": "object",
                "additionalProperties": False,
                "required": ["source", "decision"],
                "properties": {
                    "source": {"type": "string", "enum": list(excerpts)},
                    "decision": {"type": "string", "enum": choices},
                },
            }
            prompt = (
                CASES[case][1]
                + " Select one decision and the most relevant source from the following evidence. "
                + "Possible decisions: "
                + json.dumps(choices)
                + ". Evidence: "
                + json.dumps(excerpts)
            )
            start = time.monotonic()
            response = (
                client.post(
                    "/api/chat",
                    json={
                        "model": data["model"],
                        "messages": [{"role": "user", "content": prompt}],
                        "format": schema,
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 128},
                    },
                )
                .raise_for_status()
                .json()
            )
            assert response["done"] and response.get("done_reason") != "length"
            answer = json.loads(response["message"]["content"])
            validate(answer, schema)
            results.append(
                {
                    "case": case,
                    "repeat": row["repeat"],
                    "response": answer,
                    "expected_decision": expected,
                    "correct_decision": answer["decision"] == expected,
                    "gold_source_selected": answer["source"] == row["gold_title"],
                    "seconds": round(time.monotonic() - start, 3),
                    "input_tokens": response["prompt_eval_count"],
                    "output_tokens": response["eval_count"],
                }
            )
    filename = "reader-fixed.json" if args.reference else "reader.json"
    (root / filename).write_text(json.dumps(results, indent=2) + "\n")


if __name__ == "__main__":
    main()
