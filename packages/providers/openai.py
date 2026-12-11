import asyncio
import json
from typing import Any

import httpx
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from pydantic import SecretStr

from .contracts import (
    Capabilities,
    ModelConfig,
    Plan,
    ProviderError,
    Request,
    Result,
    ToolCall,
    Usage,
)


class OpenAIResponses:
    capabilities = Capabilities(structured_output=True, tool_calls=True, usage=True)

    def __init__(self, client: httpx.AsyncClient, key: SecretStr, config: ModelConfig) -> None:
        self.client = client
        self.key = key
        self.config = config

    async def plan(self, request: Request) -> Result:
        tools = {tool.name: tool for tool in request.tools}
        if len(tools) != len(request.tools):
            raise ProviderError("duplicate_tool")
        try:
            for tool in tools.values():
                Draft202012Validator.check_schema(tool.parameters)
        except SchemaError:
            raise ProviderError("invalid_tool_schema") from None
        payload = {
            "model": self.config.model,
            "input": request.objective,
            "store": False,
            "max_output_tokens": self.config.max_output_tokens,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": "investigation_plan",
                    "schema": Plan.model_json_schema(),
                    "strict": True,
                }
            },
            "tools": [
                {"type": "function", **tool.model_dump(), "strict": False}
                for tool in tools.values()
            ],
        }
        for attempt in range(self.config.retries + 1):
            try:
                response = await self.client.post(
                    "https://api.openai.com/v1/responses",
                    json=payload,
                    headers={"Authorization": f"Bearer {self.key.get_secret_value()}"},
                    timeout=self.config.timeout_seconds,
                    follow_redirects=False,
                )
            except httpx.TimeoutException:
                # A timed-out POST might already have been billed.
                raise ProviderError("timeout") from None
            except httpx.RequestError:
                raise ProviderError("transport_error") from None
            if response.status_code in (429, 503) and attempt < self.config.retries:
                try:
                    delay = float(response.headers.get("Retry-After", 2**attempt))
                except ValueError:
                    delay = 2**attempt
                if 0 <= delay <= 5:
                    await asyncio.sleep(delay)
                    continue
            if response.status_code != 200:
                code = {401: "authentication", 403: "authorization", 429: "rate_limit"}.get(
                    response.status_code, "upstream_error"
                )
                raise ProviderError(code)
            try:
                return self._parse(response.json(), request)
            except (ValueError, KeyError, TypeError, AttributeError, ValidationError):
                raise ProviderError("invalid_response") from None
        raise ProviderError("retry_exhausted")

    def _parse(self, body: dict[str, Any], request: Request) -> Result:
        if body["status"] != "completed":
            raise ProviderError("incomplete_response")
        tools = {tool.name: tool for tool in request.tools}
        calls = []
        plans = []
        for item in body["output"]:
            if item["type"] == "function_call":
                tool = tools.get(item["name"])
                if tool is None:
                    raise ProviderError("unexpected_tool")
                args = json.loads(item["arguments"])
                Draft202012Validator(tool.parameters).validate(args)
                calls.append(ToolCall(call_id=item["call_id"], name=tool.name, arguments=args))
            elif item["type"] == "message":
                for part in item["content"]:
                    if part["type"] == "refusal":
                        raise ProviderError("refusal")
                    if part["type"] == "output_text":
                        plans.append(Plan.model_validate_json(part["text"]))
        if len(plans) > 1 or (not plans and not calls):
            raise ProviderError("invalid_response")
        raw = body.get("usage")
        usage = (
            None
            if raw is None
            else Usage(input_tokens=raw["input_tokens"], output_tokens=raw["output_tokens"])
        )
        return Result(
            plan=plans[0] if plans else None,
            calls=tuple(calls),
            usage=usage,
            estimated_usd=usage.estimate(self.config) if usage else None,
        )
