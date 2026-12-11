"""Exercise a persisted human interrupt across API, worker and PostgreSQL process restarts."""

import argparse
import json
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx

from scripts.release_probe import Probe


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("phase", choices=("park", "resume"))
    p.add_argument("ticket", type=Path)
    args = p.parse_args()
    base = os.environ["AXI_SMOKE_BASE"]
    if args.phase == "park":
        probe = Probe(base, "Recovery " + uuid4().hex[:8])
        rid = probe.run("Review synthetic timeout observations", "incident", deliver=True)
        args.ticket.write_text(
            json.dumps({"tenant": probe.tenant, "run": rid, "accounts": probe.accounts})
        )
        args.ticket.chmod(0o600)
        print("Parked at durable approval interrupt.")
        return
    data = json.loads(args.ticket.read_text())
    root = "/v1/tenants/" + data["tenant"]
    rid = data["run"]
    with httpx.Client(base_url=base, trust_env=False, timeout=5) as c:
        for _ in range(100):
            try:
                if c.get("/health/ready").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.15)

        def login(role: str) -> dict[str, str]:
            user, pw = data["accounts"][role]
            r = c.post(
                "/v1/auth/login",
                headers={"X-AXI-Client": "1"},
                json={"login": user, "password": pw},
            )
            r.raise_for_status()
            return {"X-CSRF-Token": r.json()["csrf_token"]}

        proof = login("approver")
        approval = next(a for a in c.get(root + "/approvals").json() if a["run_id"] == rid)
        c.post(
            root + "/approvals/" + rid,
            headers=proof,
            json={"approve": True, "payload_hash": approval["payload_hash"]},
        ).raise_for_status()
        login("operator")
        for _ in range(100):
            if c.get(root + "/runs/" + rid).json()["status"] == "COMPLETED":
                break
            time.sleep(0.1)
        kinds = [e["kind"] for e in c.get(root + "/runs/" + rid + "/events").json()]
        assert kinds.count("report.delivered") == 1 and kinds[-1] == "run.completed"
    args.ticket.unlink()
    print(
        "Verified checkpoint recovery after three process restarts and exactly one approved inbox delivery."
    )


if __name__ == "__main__":
    main()
