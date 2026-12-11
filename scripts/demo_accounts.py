"""Create a private demo workspace. Credentials appear once on the local terminal."""

import secrets

from apps.api.axi.admin import provision
from apps.api.axi.config import Settings


def main() -> None:
    workspace = "Evidence lab " + secrets.token_hex(3)
    for role in ("operator", "approver"):
        login = role + "-" + secrets.token_hex(3)
        password = secrets.token_urlsafe(18)
        tenant = provision(Settings().database(migration=True), workspace, login, password, role)
        print(f"{role}: {login}   password: {password}")
    print(f"Workspace: {workspace} ({tenant})")


if __name__ == "__main__":
    main()
