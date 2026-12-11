"""Consume private stdin from the Compose seeder to run the browser acceptance suite."""

import json
import os
import subprocess
import sys

credentials = json.load(sys.stdin)
env = dict(os.environ)
for role, (login, password) in credentials.items():
    key = "AXI_E2E_" + role.upper()
    env.update({key: login, key + "_PASSWORD": password})
subprocess.run(["npx", "--no-install", "playwright", "test"], cwd="apps/web", env=env, check=True)
