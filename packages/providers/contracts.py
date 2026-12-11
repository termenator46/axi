from decimal import Decimal
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Capabilities(Contract):
    structured_output: bool
    tool_calls: bool
    usage: bool


class ModelConfig(Contract):
    model: str = Field(min_length=1, max_length=128)
    timeout_seconds: float = Field(default=20, gt=0, le=60)
    retries: int = Field(default=0, ge=0, le=2)
    max_output_tokens: int = Field(default=512, ge=16, le=4096)
    input_per_million: Decimal | None = Field(default=None, ge=0)
    output_per_million: Decimal | None = Field(default=None, ge=0)


class Tool(Contract):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    description: str
    parameters: dict[str, Any]


class Request(Contract):
    objective: str = Field(min_length=1, max_length=4000)
    tools: tuple[Tool, ...] = ()


class Plan(Contract):
    objective: str
    checks: list[str]


class ToolCall(Contract):
    call_id: str
    name: str
    arguments: dict[str, Any]


class Usage(Contract):
    input_tokens: int = Field(ge=0, strict=True)
    output_tokens: int = Field(ge=0, strict=True)

    def estimate(self, config: ModelConfig) -> Decimal | None:
        if config.input_per_million is None or config.output_per_million is None:
            return None
        return (
            self.input_tokens * config.input_per_million
            + self.output_tokens * config.output_per_million
        ) / Decimal(1_000_000)


class Result(Contract):
    plan: Plan | None = None
    calls: tuple[ToolCall, ...] = ()
    usage: Usage | None = None
    estimated_usd: Decimal | None = None


class ProviderError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Provider(Protocol):
    capabilities: Capabilities

    async def plan(self, request: Request) -> Result: ...


class IntegrationContract(Contract):
    name: Literal["anthropic", "nim"]
    endpoint_path: str
    tool_field: str
    schema_field: str
    status: Literal["contract_only"] = "contract_only"


FUTURE = (
    IntegrationContract(
        name="anthropic",
        endpoint_path="/v1/messages",
        tool_field="tools[].input_schema",
        schema_field="output_config.format",
    ),
    IntegrationContract(
        name="nim",
        endpoint_path="/v1/chat/completions",
        tool_field="tools[].function",
        schema_field="model-dependent response_format",
    ),
)
