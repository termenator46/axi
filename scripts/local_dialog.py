"""Exercise a real local planner, typed model tool proposal, registered MCP read and cited final answer."""

import asyncio
import json
import os
import secrets
import socket
import subprocess
import sys
from time import perf_counter
from urllib.parse import urlsplit

import httpx
from jsonschema import validate

from packages.providers.catalog import enabled, plan
from packages.tools.registry import connect, remote_records, shape_digest


async def main() -> None:
    origin = os.environ.get("AXI_OLLAMA_ORIGIN", "http://127.0.0.1:11434")
    if urlsplit(origin).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("Local acceptance requires a loopback Ollama endpoint")
    model = enabled().get("ollama")
    if not model:
        raise ValueError("Set AXI_ENABLED_PROVIDERS=demo,ollama first")
    objective = "Compare the payment callback with the later API snapshot for DEMO-42."
    start = perf_counter()
    planned = await plan("ollama", model, objective)
    assert planned.plan and planned.usage
    os.environ["AXI_RECORDS_MCP_TOKEN"] = secrets.token_urlsafe(32)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "packages.tools.registry:remote_app",
            "--factory",
            "--port",
            str(port),
            "--no-access-log",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    usage = [planned.usage.model_dump()]
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=90) as client:

            async def structured(prompt, schema):
                r = await client.post(
                    origin + "/api/chat",
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": prompt}],
                        "format": schema,
                        "stream": False,
                        "options": {"temperature": 0, "num_predict": 300},
                    },
                )
                r.raise_for_status()
                body = r.json()
                assert body["done"] and body.get("done_reason") != "length"
                value = json.loads(body["message"]["content"])
                validate(value, schema)
                usage.append(
                    {"input_tokens": body["prompt_eval_count"], "output_tokens": body["eval_count"]}
                )
                return value

            for _ in range(100):
                try:
                    if (await client.get(url)).status_code == 401:
                        break
                except httpx.TransportError:
                    pass
                await asyncio.sleep(0.1)
            async with connect(url) as session:
                tool = (await session.list_tools()).tools[0]
                assert tool.name == "get_test_resource"
                os.environ["AXI_RECORDS_SCHEMA_SHA256"] = shape_digest(tool.inputSchema)
            proposal = await structured(
                objective
                + " Select the record from integration (payment records) or incident (gateway logs). Propose the registered tool call.",
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "tool": {"enum": ["get_test_resource"]},
                        "record": {"enum": ["integration", "incident"]},
                    },
                    "required": ["tool", "record"],
                },
            )
            if proposal["record"] != "integration":
                print(
                    json.dumps(
                        {
                            "model": model,
                            "plan": planned.plan.checks,
                            "proposal": proposal,
                            "error": "irrelevant_resource",
                            "usage_by_call": usage,
                            "elapsed_seconds": round(perf_counter() - start, 3),
                        },
                        indent=2,
                    )
                )
                raise RuntimeError("Model chose an irrelevant resource")
            items = await remote_records(url, proposal["record"])
            answer = await structured(
                "Which observation is later? Return its source ID and copy the exact excerpt. Evidence: "
                + json.dumps(items),
                {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "source_id": {
                            "type": "string",
                            "enum": [item["source_id"] for item in items],
                        },
                        "observation": {
                            "type": "string",
                            "enum": [item["excerpt"] for item in items],
                        },
                    },
                    "required": ["source_id", "observation"],
                },
            )
            expected = items[1]
            assert answer == {
                "source_id": expected["source_id"],
                "observation": expected["excerpt"],
            }, answer
            print(
                json.dumps(
                    {
                        "model": model,
                        "plan": planned.plan.checks,
                        "proposal": proposal,
                        "answer": answer,
                        "usage_by_call": usage,
                        "elapsed_seconds": round(perf_counter() - start, 3),
                    },
                    indent=2,
                )
            )
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    asyncio.run(main())
