"""Run real end-to-end benchmarks and optional browser/local inference checks on a disposable stack."""

import argparse
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import httpx

from apps.api.axi.admin import provision
from apps.api.axi.config import Settings
from packages.evaluation.suite import DATASET, QUESTIONS


class Probe:
    def __init__(self, base: str, workspace: str):
        self.base = base
        self.client = httpx.Client(base_url=base, trust_env=False, timeout=60)
        self.accounts = {}
        for role in ("operator", "approver"):
            login = role + "-" + secrets.token_hex(5)
            password = secrets.token_urlsafe(24)
            self.tenant = provision(
                Settings().database(migration=True), workspace, login, password, role
            )
            self.accounts[role] = (login, password)
        user, pw = self.accounts["operator"]
        resp = self.client.post(
            "/v1/auth/login", json={"login": user, "password": pw}, headers={"X-AXI-Client": "1"}
        )
        resp.raise_for_status()
        self.csrf = resp.json()["csrf_token"]
        self.root = "/v1/tenants/" + self.tenant

    def run(
        self,
        objective: str,
        scenario: str,
        provider: str = "demo",
        deliver: bool = False,
        collection: str = "handbook",
    ):
        response = self.client.post(
            self.root + "/runs",
            json={
                "objective": objective,
                "provider": provider,
                "options": {"scenario": scenario, "deliver": deliver, "collection": collection},
            },
            headers={"X-CSRF-Token": self.csrf, "Idempotency-Key": uuid4().hex},
        )
        response.raise_for_status()
        rid = response.json()["id"]
        for _ in range(600):
            run = self.client.get(self.root + "/runs/" + rid).json()
            if run["status"] in {"COMPLETED", "AWAITING_APPROVAL"}:
                return rid
            if run["status"] in {"FAILED", "CANCELLED"}:
                raise RuntimeError(
                    self.client.get(self.root + "/runs/" + rid + "/events").json()[-1]
                )
            time.sleep(0.15)
        raise TimeoutError(rid)

    def benchmark(self, out: Path):
        samples = []
        for scenario, questions in QUESTIONS.items():
            for question in questions:
                rid = self.run(question, scenario)
                r = self.client.post(
                    self.root + "/evaluations/" + rid, json={}, headers={"X-CSRF-Token": self.csrf}
                )
                r.raise_for_status()
                samples.append(r.json())
        data = {
            "dataset": DATASET,
            "timestamp": datetime.now(UTC).isoformat(),
            "machine": platform.machine(),
            "mode": "observed deterministic CPU",
            "samples": samples,
        }
        out.write_text(json.dumps(data, indent=2) + "\n")
        print("Paired benchmark:", len(samples), "cases", flush=True)

    def seed_browser(self):
        for scenario, title in [
            ("research", "Verify callback delivery policy"),
            ("incident", "Investigate upstream latency after the timeout change"),
            ("integration", "Compare callback and API observations for DEMO-42"),
        ]:
            self.run(title, scenario)
        self.run("Review incident evidence before delivery", "incident", deliver=True)

    def browser(self, capture: Path | None = None):
        if not capture:
            self.seed_browser()
        mark = socket.socket()
        mark.bind(("127.0.0.1", 0))
        port = mark.getsockname()[1]
        mark.close()
        origin = f"http://127.0.0.1:{port}"
        env = {
            **{
                key: os.environ[key]
                for key in ("PATH", "HOME", "AXI_CHROMIUM", "AXI_CAPTURE")
                if key in os.environ
            },
            "AXI_API_ORIGIN": self.base,
            "NEXT_TELEMETRY_DISABLED": "1",
            "AXI_WEB_ORIGIN": origin,
        }
        static = Path("apps/web/.next/standalone/.next/static")
        shutil.copytree("apps/web/.next/static", static, dirs_exist_ok=True)
        env.update({"HOSTNAME": "127.0.0.1", "PORT": str(port)})
        server = subprocess.Popen(
            ["node", "server.js"],
            cwd="apps/web/.next/standalone",
            env=env,
        )
        try:
            for _ in range(60):
                try:
                    if httpx.get(origin, trust_env=False).status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.25)
            for role, (login, pw) in self.accounts.items():
                env["AXI_E2E_" + role.upper()] = login
                env["AXI_E2E_" + role.upper() + "_PASSWORD"] = pw
            command = ["npx", "--no-install", "playwright", "test"]
            if capture:
                env["AXI_CAPTURE_DIR"] = str(capture)
                command = ["node", "capture.mjs"]
            subprocess.run(command, cwd="apps/web", env=env, check=True)
        finally:
            server.terminate()
            server.wait(timeout=20)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--local-model", action="store_true")
    args = parser.parse_args()
    base = os.environ["AXI_SMOKE_BASE"]
    probe = Probe(base, "Engineering investigations")
    if args.benchmark:
        probe.benchmark(args.benchmark)
    if args.local_model:
        rid = probe.run(
            "Compare the timestamps of a callback and a later status snapshot.",
            "integration",
            "ollama",
        )
        events = probe.client.get(probe.root + "/runs/" + rid + "/events").json()
        info = next(
            e["details"]["result"]
            for e in events
            if e["kind"] == "stage.completed" and e["details"]["agent"] == "planner"
        )
        print("Verified local graph planner:", json.dumps(info), flush=True)
    if args.browser:
        Probe(base, "Evidence engineering").browser()


if __name__ == "__main__":
    main()
