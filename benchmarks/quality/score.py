"""Score archived paired samples offline. Titles are stable identifiers in this fixed corpus."""

import asyncio
import json
import os
import sys
from importlib.metadata import version
from pathlib import Path
from statistics import mean

os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"
os.environ["RAGAS_DO_NOT_TRACK"] = "true"

from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase
from ragas.dataset_schema import SingleTurnSample
from ragas.metrics import IDBasedContextRecall


class ToolSetMatch(BaseMetric):
    threshold = 1.0

    def measure(self, test_case: LLMTestCase) -> float:
        self.score = float(
            sorted(json.loads(test_case.actual_output))
            == sorted(json.loads(test_case.expected_output))
        )
        self.success = self.score == 1.0
        return self.score

    async def a_measure(self, test_case: LLMTestCase) -> float:
        return self.measure(test_case)

    def is_successful(self) -> bool:
        return self.success

    @property
    def __name__(self) -> str:
        return "Exact allowed tool calls"


async def main() -> None:
    source, destination = map(Path, sys.argv[1:])
    data = json.loads(source.read_text())
    metric = IDBasedContextRecall()
    output = {
        "dataset": data["dataset"],
        "cases": len(data["samples"]),
        "frameworks": {k: version(k) for k in ("ragas", "deepeval")},
    }
    for mode in ("single", "graph"):
        recalls, tools = [], []
        for case in data["samples"]:
            arm = case[mode]
            recalls.append(
                await metric.single_turn_ascore(
                    SingleTurnSample(
                        retrieved_context_ids=arm["retrieved_titles"],
                        reference_context_ids=arm["gold_titles"],
                    )
                )
            )
            expected = ["generate_report", "search_documents"]
            if case["scenario"] != "research":
                expected.append("get_test_resource")
            tools.append(
                ToolSetMatch().measure(
                    LLMTestCase(
                        input=case["objective"],
                        actual_output=json.dumps(arm["tools"]),
                        expected_output=json.dumps(expected),
                    )
                )
            )
        output[mode] = {
            "ragas_context_id_recall": mean(recalls),
            "deepeval_exact_tool_match": mean(tools),
        }
    destination.write_text(json.dumps(output, indent=2) + "\n")
    print(json.dumps(output))


if __name__ == "__main__":
    asyncio.run(main())
