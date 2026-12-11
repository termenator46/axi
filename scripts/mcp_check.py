"""Exercise discovery, scoped credentials, schema pinning and execution over real HTTP."""

import asyncio
import os
import secrets
import socket
import subprocess
import sys
import time

import httpx

from packages.agents.policy import PolicyError
from packages.tools.registry import connect, remote_records, shape_digest


async def check(url: str) -> None:
    async with connect(url) as client:
        tools = (await client.list_tools()).tools
        assert [t.name for t in tools] == ["get_test_resource"]
        pin = shape_digest(tools[0].inputSchema)
    os.environ["AXI_RECORDS_SCHEMA_SHA256"] = "0" * 64
    try:
        await remote_records(url, "integration")
    except BaseExceptionGroup as exc:
        assert "mcp_schema_changed" in repr(exc)
    except PolicyError as exc:
        assert str(exc) == "mcp_schema_changed"
    else:
        raise AssertionError("Changed schema was accepted")
    os.environ["AXI_RECORDS_SCHEMA_SHA256"] = pin
    records = await remote_records(url, "integration")
    assert records[0]["source_id"] == "fixture:payment-42:callback"
    print(
        "Remote MCP verified: authentication, discovery, schema change refusal and exact record.",
        pin,
    )


def main() -> None:
    os.environ["AXI_RECORDS_MCP_TOKEN"] = secrets.token_urlsafe(32)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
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
        ]
    )
    try:
        for _ in range(60):
            try:
                if httpx.get(url, trust_env=False).status_code == 401:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.1)
        asyncio.run(check(url))
    finally:
        server.terminate()
        server.wait(timeout=10)


if __name__ == "__main__":
    main()
