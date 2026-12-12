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


@pytest.mark.parametrize("kind", ["nim", "anthropic"])
@pytest.mark.parametrize(
    "mode", ["valid", "unregistered", "invalid_args", "rate_limit", "auth", "malformed"]
)
def test_tool_contract_and_failures(kind, mode):
    from packages.providers.contracts import ProviderError, Tool

    tool = Tool(
        name="get_test_resource",
        description="Read one registered synthetic resource.",
        parameters={
            "type": "object",
            "properties": {"record": {"enum": ["incident"]}},
            "required": ["record"],
            "additionalProperties": False,
        },
    )

    def handler(req):
        request = json.loads(req.content)
        proposed = request["tools"][0]
        assert (proposed["function"] if kind == "nim" else proposed)["name"] == tool.name
        if mode == "rate_limit":
            return httpx.Response(429)
        if mode == "auth":
            return httpx.Response(401)
        if mode == "malformed":
            return httpx.Response(200, json={})
        name = "unknown" if mode == "unregistered" else tool.name
        args = {"record": "outside" if mode == "invalid_args" else "incident"}
        if kind == "nim":
            call = {"id": "test", "function": {"name": name, "arguments": json.dumps(args)}}
            return httpx.Response(
                200,
                json={
                    "choices": [{"finish_reason": "tool_calls", "message": {"tool_calls": [call]}}]
                },
            )
        return httpx.Response(
            200,
            json={
                "stop_reason": "tool_use",
                "content": [{"type": "tool_use", "name": name, "input": args, "id": "test"}],
            },
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = MessagesProvider(kind, ModelConfig(model="fixture"), client)
            return await adapter.plan(Request(objective="Check an incident", tools=(tool,)))

    if mode == "valid":
        result = asyncio.run(run())
        assert result.calls[0].arguments == {"record": "incident"}
    else:
        expected = {
            "auth": "authentication",
            "malformed": "invalid_response",
            "rate_limit": "rate_limit",
        }.get(mode, "unexpected_tool")
        with pytest.raises(ProviderError, match=expected):
            asyncio.run(run())
