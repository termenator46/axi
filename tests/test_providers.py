import asyncio
import json
import secrets
from decimal import Decimal

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from apps.api.axi.config import Settings
from packages.providers.contracts import ModelConfig, ProviderError, Request, Tool, Usage
from packages.providers.demo import DemoProvider
from packages.providers.openai import OpenAIResponses


def run(handler, request=None, **opts):
    async def invoke():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            config = ModelConfig(
                model="contract-model", input_per_million=1, output_per_million=4, **opts
            )
            return await OpenAIResponses(client, SecretStr(secrets.token_hex()), config).plan(
                request or Request(objective="Check timestamps")
            )

    return asyncio.run(invoke())


def message():
    return {
        "status": "completed",
        "output": [
            {
                "type": "message",
                "content": [
                    {
                        "type": "output_text",
                        "text": json.dumps(
                            {"objective": "Check timestamps", "checks": ["compare"]}
                        ),
                    }
                ],
            }
        ],
        "usage": {"input_tokens": 100, "output_tokens": 10},
    }


def test_wire_and_usage():
    def handler(req):
        data = json.loads(req.content)
        assert req.url == httpx.URL("https://api.openai.com/v1/responses")
        assert req.headers["Authorization"].startswith("Bearer ")
        assert data["store"] is False and data["text"]["format"]["strict"]
        assert data["text"]["format"]["schema"]["additionalProperties"] is False
        return httpx.Response(200, json=message())

    result = run(handler)
    assert result.plan.checks == ["compare"]
    assert result.estimated_usd == Decimal("0.00014")


def test_tool_call():
    tool = Tool(
        name="search_docs",
        description="Search documents",
        parameters={
            "type": "object",
            "properties": {"query": {"type": "string"}},
            "required": ["query"],
        },
    )
    body = {
        "status": "completed",
        "output": [
            {
                "type": "function_call",
                "call_id": "item1",
                "name": tool.name,
                "arguments": '{"query":"callback"}',
            }
        ],
    }

    def handler(req):
        assert json.loads(req.content)["tools"][0]["type"] == "function"
        return httpx.Response(200, json=body)

    result = run(handler, Request(objective="Find spec", tools=(tool,)))
    assert result.calls[0].arguments == {"query": "callback"}
    assert result.usage is None and result.estimated_usd is None
    body["output"][0]["arguments"] = '{"query":4}'
    with pytest.raises(ProviderError, match="invalid_response"):
        run(handler, Request(objective="Find spec", tools=(tool,)))
    with pytest.raises(ProviderError, match="unexpected_tool"):
        run(lambda _: httpx.Response(200, json=body))


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "authentication"), (403, "authorization"), (429, "rate_limit"), (500, "upstream_error")],
)
def test_provider_errors(status, code):
    with pytest.raises(ProviderError, match=code):
        run(lambda _: httpx.Response(status))


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"status": "incomplete"}, "incomplete_response"),
        ({"status": "completed", "output": []}, "invalid_response"),
        (
            {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal"}]}],
            },
            "refusal",
        ),
        ({"unexpected": True}, "invalid_response"),
    ],
)
def test_invalid_outputs(body, code):
    with pytest.raises(ProviderError, match=code):
        run(lambda _: httpx.Response(200, json=body))


def test_retry_and_timeout():
    calls = []

    def handler(req):
        calls.append(req)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json=message())

    assert run(handler, retries=1).plan and len(calls) == 2

    def timeout(req):
        raise httpx.ReadTimeout("timeout")

    with pytest.raises(ProviderError, match="timeout"):
        run(timeout, retries=2)


def test_deterministic_and_unknown_cost():
    demo = DemoProvider()
    request = Request(objective="Review a synthetic incident")
    a = asyncio.run(demo.plan(request))
    assert a == asyncio.run(demo.plan(request)) and a.estimated_usd == 0
    assert Usage(input_tokens=1, output_tokens=2).estimate(ModelConfig(model="x")) is None


@pytest.mark.parametrize(
    "settings",
    [
        {"session_seconds": 10},
        {"environment": "production", "cookie_secure": False},
        {"database_url": "sqlite:///demo"},
        {"redis_url": "https://cache.invalid"},
    ],
)
def test_bad_config(settings):
    with pytest.raises(ValidationError):
        Settings(**settings)


def test_demo_scenarios_and_capability_boundary():
    demo = DemoProvider()
    plans = [
        asyncio.run(demo.plan(Request(objective=q))).plan
        for q in (
            "Compare callback status",
            "Inspect synthetic incident logs",
            "Review documentation",
        )
    ]
    assert len({p.checks[0] for p in plans}) == 3
    request = Request(
        objective="read", tools=(Tool(name="read", description="read", parameters={}),)
    )
    with pytest.raises(ProviderError, match="unsupported_tools"):
        asyncio.run(demo.plan(request))
