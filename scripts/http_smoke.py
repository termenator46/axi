"""Check an isolated running stack over TCP using an ephemeral synthetic operator."""

import os
import secrets
import time
from uuid import uuid4

import httpx

from apps.api.axi.admin import provision
from apps.api.axi.config import Settings


def main() -> None:
    base = os.environ.get("AXI_SMOKE_BASE", "http://api:8000")
    login = f"smoke-{uuid4().hex}"
    password = secrets.token_urlsafe(32)
    tenant = provision(Settings().database(migration=True), login, login, password, "operator")
    with httpx.Client(base_url=base, timeout=4, trust_env=False) as client:
        for _ in range(50):
            try:
                if client.get("/health/ready").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.25)
        client.get("/health/ready").raise_for_status()
        auth = client.post(
            "/v1/auth/login",
            json={"login": login, "password": password},
            headers={"X-AXI-Client": "1"},
        )
        auth.raise_for_status()
        headers = {"X-CSRF-Token": auth.json()["csrf_token"], "Idempotency-Key": uuid4().hex}
        body = {"objective": "Compare synthetic event timestamps for DEMO-42."}
        path = f"/v1/tenants/{tenant}/runs"
        first = client.post(path, json=body, headers=headers)
        assert first.status_code == 202, first.text
        second = client.post(path, json=body, headers=headers)
        assert second.status_code == 200 and second.json()["id"] == first.json()["id"]
        events = f"{path}/{first.json()['id']}/events"
        for _ in range(50):
            if [e["kind"] for e in client.get(events).json()] == ["run.created", "intake.prepared"]:
                break
            time.sleep(0.25)
        else:
            raise RuntimeError("Worker did not prepare the intake")
        assert client.post("/v1/auth/logout", headers=headers).status_code == 204
        assert client.get(events).status_code == 401
        print("HTTP smoke passed: readiness, login, create, replay, worker event, logout.")


if __name__ == "__main__":
    main()
