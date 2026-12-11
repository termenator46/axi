from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from packages.agents.policy import Options, ProviderName


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    login: str = Field(pattern=r"^[a-z0-9_.-]{1,64}$")
    password: SecretStr = Field(min_length=1, max_length=256)


class LoginResult(BaseModel):
    csrf_token: str


class NewRun(Input):
    objective: str = Field(min_length=1, max_length=4000)
    provider: ProviderName = "demo"
    options: Options = Field(default_factory=Options)

    @field_validator("objective")
    @classmethod
    def clean(cls, value: str) -> str:
        if not value.strip() or "\x00" in value:
            raise ValueError("Objective must contain text")
        return value.strip()


class Run(BaseModel):
    id: UUID
    tenant_id: UUID
    owner_id: UUID
    objective: str
    provider: str
    status: Literal[
        "CREATED",
        "PLANNING",
        "RUNNING",
        "VALIDATING",
        "RETRYING",
        "AWAITING_APPROVAL",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    ]
    created_at: datetime


class Event(BaseModel):
    seq: int
    kind: str
    details: dict[str, Any]
    created_at: datetime
