"""Deploy-time remote MCP registry for the read-only observation service."""

import hashlib
import ipaddress
import json
import os
import secrets
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from urllib.parse import urlparse

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.server.fastmcp import FastMCP
from starlette.types import ASGIApp, Receive, Scope, Send

from packages.agents.policy import PolicyError


def shape_digest(schema: dict[str, Any]) -> str:
    return hashlib.sha256(
        json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def endpoint() -> str | None:
    url = os.getenv("AXI_RECORDS_MCP_URL")
    if not url:
        return None
    parsed = urlparse(url)
    try:
        loopback = ipaddress.ip_address(parsed.hostname or "").is_loopback
    except ValueError:
        loopback = False
    if (
        not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or not (parsed.scheme == "https" or parsed.scheme == "http" and loopback)
    ):
        raise PolicyError("invalid_mcp_registry")
    return url


@asynccontextmanager
async def connect(url: str) -> AsyncIterator[ClientSession]:
    key = os.getenv("AXI_RECORDS_MCP_TOKEN")
    if not key:
        raise PolicyError("mcp_credential_missing")
    async with httpx.AsyncClient(
        headers={"Authorization": "Bearer " + key},
        trust_env=False,
        timeout=8,
        follow_redirects=False,
    ) as client:
        async with (
            streamable_http_client(url, http_client=client) as (reader, writer, _),
            ClientSession(reader, writer) as session,
        ):
            await session.initialize()
            yield session


async def remote_records(url: str, record: str) -> list[dict[str, str]]:
    async with connect(url) as session:
        tools = (await session.list_tools()).tools
        tool = next((t for t in tools if t.name == "get_test_resource"), None)
        expected = os.getenv("AXI_RECORDS_SCHEMA_SHA256", "")
        if not tool or not secrets.compare_digest(shape_digest(tool.inputSchema), expected):
            raise PolicyError("mcp_schema_changed")
        result = await session.call_tool(tool.name, {"record": record})
        if result.isError or not result.structuredContent:
            raise PolicyError("remote_tool_error")
        items = result.structuredContent.get("result")
        if (
            not isinstance(items, list)
            or len(items) > 10
            or any(
                not isinstance(e, dict)
                or set(e) != {"source_id", "title", "excerpt"}
                or any(not isinstance(v, str) or len(v) > 4096 for v in e.values())
                for e in items
            )
        ):
            raise PolicyError("invalid_remote_result")
        return items


def remote_app() -> ASGIApp:
    from .gateway import RECORDS

    token = os.environ["AXI_RECORDS_MCP_TOKEN"]
    if len(token) < 24:
        raise ValueError("Remote MCP requires a strong service token")
    server = FastMCP("axi-observations", stateless_http=True, json_response=True)

    @server.tool()
    def get_test_resource(record: str) -> list[dict[str, str]]:
        if record not in RECORDS:
            raise ValueError("unknown_resource")
        return RECORDS[record]

    app = server.streamable_http_app()

    async def guarded(scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and not secrets.compare_digest(
            dict(scope["headers"]).get(b"authorization", b""), ("Bearer " + token).encode()
        ):
            from starlette.responses import Response

            await Response(status_code=401)(scope, receive, send)
            return
        await app(scope, receive, send)

    return guarded
