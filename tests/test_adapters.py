import asyncio
import json

import httpx
import pytest

from packages.providers.catalog import MessagesProvider
from packages.providers.contracts import ModelConfig, Request


@pytest.mark.parametrize("kind", ["anthropic", "nim", "ollama"])
def test_provider_wires(kind):
    body = json.dumps({"objective": "Find evidence", "checks": ["Verify timestamp"]})

    def handler(req):
        payload = json.loads(req.content)
        if kind == "nim":
            assert (
                req.url.path == "/v1/chat/completions"
                and payload["response_format"]["type"] == "json_schema"
            )
            response = {
                "choices": [{"finish_reason": "stop", "message": {"content": body}}],
                "usage": {"prompt_tokens": 4, "completion_tokens": 2},
            }
        elif kind == "anthropic":
            assert (
                req.url.path == "/v1/messages"
                and payload["output_config"]["format"]["type"] == "json_schema"
            )
            response = {
                "stop_reason": "end_turn",
                "content": [{"type": "text", "text": body}],
                "usage": {"input_tokens": 4, "output_tokens": 2},
            }
        else:
            assert (
                req.url.path == "/api/chat" and payload["format"]["additionalProperties"] is False
            )
            response = {
                "done": True,
                "message": {"content": body},
                "prompt_eval_count": 4,
                "eval_count": 2,
            }
        return httpx.Response(200, json=response)

    async def call():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            r = await MessagesProvider(kind, ModelConfig(model="test"), client).plan(
                Request(objective="Find evidence")
            )
            assert r.usage.input_tokens == 4 and r.plan.checks == ["Verify timestamp"]

    asyncio.run(call())


def test_external_endpoint_policy(monkeypatch):
    from packages.tools.registry import endpoint

    monkeypatch.setenv("AXI_RECORDS_MCP_URL", "http://unregistered.example/x")
    with pytest.raises(Exception, match="invalid_mcp_registry"):
        endpoint()
