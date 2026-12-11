"""Run-scoped official MCP client/server. Host policy binds the tenant and permitted tools."""

import asyncio
import json
import os
from datetime import timedelta
from typing import Any
from uuid import UUID

import httpx
from fastapi import FastAPI, HTTPException
from jsonschema import Draft202012Validator
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from mcp.types import TextContent
from sqlalchemy.ext.asyncio import AsyncSession

from packages.agents.policy import Options, PolicyError
from packages.knowledge.store import search

fixture = FastAPI(title="AXI synthetic observations", docs_url=None, openapi_url=None)
RECORDS = {
    "integration": [
        {
            "source_id": "fixture:payment-42:callback",
            "title": "Callback · DEMO-42",
            "excerpt": "10:00 UTC · DEMO-42 · callback status pending.",
        },
        {
            "source_id": "fixture:payment-42:snapshot",
            "title": "API snapshot · DEMO-42",
            "excerpt": "10:02 UTC · DEMO-42 · snapshot status settled.",
        },
    ],
    "incident": [
        {
            "source_id": "fixture:gateway:config",
            "title": "Synthetic change record",
            "excerpt": "09:00 UTC · upstream timeout changed from 2000 ms to 500 ms.",
        },
        {
            "source_id": "fixture:gateway:latency",
            "title": "Synthetic latency series",
            "excerpt": "09:05 UTC · upstream p95 latency reached 840 ms.",
        },
    ],
}


@fixture.get("/records/{record}")
async def resource(record: str) -> list[dict[str, str]]:
    if record not in RECORDS:
        raise HTTPException(404)
    return RECORDS[record]


def report_for(objective: str, evidence: list[dict[str, Any]], scenario: str) -> dict[str, Any]:
    chosen = [e for e in evidence if e["source_id"].startswith("fixture:")]
    documents = [e for e in evidence if not e["source_id"].startswith("fixture:")]
    chosen.extend(documents[:1])
    return {
        "objective": objective,
        "observations": [{"text": e["excerpt"], "source_id": e["source_id"]} for e in chosen],
        "open_question": {
            "integration": "Delivery order and root cause require a delivery receipt.",
            "incident": "Confirm causality against an independent trace before remediation.",
            "research": "Check whether a newer policy supersedes the cited version.",
        }[scenario],
        "sources": evidence,
    }


def validate_report(report: dict[str, Any], evidence: list[dict[str, Any]]) -> bool:
    sources = {e["source_id"]: e["excerpt"] for e in evidence}
    return (
        bool(sources)
        and bool(report.get("observations"))
        and all(
            o.get("source_id") in sources and sources[o["source_id"]] == o.get("text")
            for o in report["observations"]
        )
    )


async def call_tool(
    name: str, args: dict[str, Any], *, options: Options, db: AsyncSession, tenant: UUID
) -> Any:
    if name not in options.tools:
        raise PolicyError("tool_denied")
    server = FastMCP("axi-evidence")

    @server.tool()
    async def search_documents(query: str) -> list[dict[str, Any]]:
        return await search(db, tenant, options.collection, query, 3)

    @server.tool()
    async def get_test_resource(record: str) -> list[dict[str, str]]:
        if record not in RECORDS or record != options.scenario:
            raise ValueError("unregistered_resource")
        from .registry import endpoint, remote_records

        remote = endpoint()
        if remote:
            return await remote_records(remote, record)
        origin = os.getenv("AXI_FIXTURE_ORIGIN")
        transport = None if origin else httpx.ASGITransport(app=fixture)
        async with httpx.AsyncClient(
            base_url=origin or "http://fixture",
            transport=transport,
            trust_env=False,
            timeout=5,
            follow_redirects=False,
        ) as client:
            async with client.stream(
                "GET", ("/sandbox" if origin else "") + "/records/" + record
            ) as r:
                r.raise_for_status()
                body = bytearray()
                async for chunk in r.aiter_bytes():
                    if len(body) + len(chunk) > 32000:
                        raise ValueError("oversize_response")
                    body.extend(chunk)
                result: list[dict[str, str]] = json.loads(body)
            if len(result) > 10 or any(
                set(e) != {"source_id", "title", "excerpt"}
                or not all(isinstance(v, str) for v in e.values())
                for e in result
            ):
                raise ValueError("invalid_fixture")
            return result

    @server.tool()
    def generate_report(objective: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
        return report_for(objective, evidence, options.scenario)

    async with (
        asyncio.timeout(20),
        create_connected_server_and_client_session(
            server, read_timeout_seconds=timedelta(seconds=15)
        ) as session,
    ):
        tools = (await session.list_tools()).tools
        tool = next((t for t in tools if t.name == name), None)
        if not tool or not Draft202012Validator(tool.inputSchema).is_valid(args):
            raise PolicyError("tool_schema_invalid")
        result = await session.call_tool(name, args)
        if result.isError:
            raise PolicyError("tool_execution_failed")
        data = result.structuredContent
        if data is not None:
            return data.get("result", data)
        if len(result.content) != 1 or not isinstance(result.content[0], TextContent):
            raise PolicyError("invalid_tool_result")
        return json.loads(result.content[0].text)
