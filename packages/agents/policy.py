from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ToolName = Literal["search_documents", "get_test_resource", "generate_report"]
Scenario = Literal["research", "integration", "incident"]
ProviderName = Literal["demo", "openai", "anthropic", "nim", "ollama"]


class Limits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    seconds: int = Field(default=240, ge=5, le=1800)
    tool_calls: int = Field(default=8, ge=1, le=16)
    iterations: int = Field(default=12, ge=1, le=32)
    retries: int = Field(default=1, ge=0, le=2)
    tokens: int = Field(default=12000, ge=64, le=32000)


def default_tools() -> list[ToolName]:
    return ["search_documents", "get_test_resource", "generate_report"]


class Options(BaseModel):
    model_config = ConfigDict(extra="forbid")
    scenario: Scenario = "integration"
    collection: str = Field(default="handbook", pattern=r"^[a-z0-9_-]{1,48}$")
    deliver: bool = False
    tools: list[ToolName] = Field(
        default_factory=default_tools,
        max_length=3,
    )
    limits: Limits = Field(default_factory=Limits)


class PolicyError(Exception):
    """Safe error code suitable for a workflow event."""
