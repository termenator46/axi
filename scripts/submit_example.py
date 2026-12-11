"""Walk through the local synthetic example with a pre-provisioned login."""

import getpass
import json
import time
from pathlib import Path
from uuid import UUID, uuid4

import httpx


def main() -> None:
    tenant = UUID(input("Tenant UUID: ").strip())
    login = input("Login: ").strip()
    with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False, timeout=10) as client:
        auth = client.post(
            "/v1/auth/login",
            json={"login": login, "password": getpass.getpass()},
            headers={"X-AXI-Client": "1"},
        )
        auth.raise_for_status()
        headers = {"X-CSRF-Token": auth.json()["csrf_token"], "Idempotency-Key": uuid4().hex}
        try:
            path = f"/v1/tenants/{tenant}/runs"
            body = json.loads(
                (Path(__file__).resolve().parents[1] / "examples/payment-status.json").read_text()
            )
            res = client.post(path, headers=headers, json=body)
            res.raise_for_status()
            run_id = res.json()["id"]
            print("Accepted:", run_id, res.status_code)
            replay = client.post(path, headers=headers, json=body)
            replay.raise_for_status()
            print("Replayed:", replay.json()["id"], replay.status_code)
            for _ in range(180):
                history = client.get(f"{path}/{run_id}/events")
                history.raise_for_status()
                if any(event["kind"] == "run.completed" for event in history.json()):
                    print(json.dumps(history.json(), indent=2))
                    return
                time.sleep(0.5)
            raise SystemExit("Investigation has not completed. Inspect docker compose logs worker.")
        finally:
            client.post("/v1/auth/logout", headers=headers).raise_for_status()


if __name__ == "__main__":
    main()
