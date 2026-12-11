"""Local owner-only account provisioning."""

import argparse
import getpass
import re
from uuid import uuid4

from sqlalchemy import create_engine, text

from .config import Settings
from .security import hasher


def provision(url: str, tenant: str, login: str, password: str, role: str) -> str:
    if not re.fullmatch(r"[a-z0-9_.-]{1,64}", login) or not 12 <= len(password) <= 256:
        raise ValueError("Use a valid lowercase login and a 12–256 character password")
    if (
        not tenant.strip()
        or len(tenant) > 100
        or role not in {"viewer", "operator", "approver", "admin"}
    ):
        raise ValueError("Invalid tenant or role")
    engine = create_engine(url, hide_parameters=True)
    try:
        with engine.begin() as db:
            tenant_id = db.execute(
                text("""INSERT INTO tenants VALUES(:id,:name)
                ON CONFLICT(name) DO UPDATE SET name=excluded.name RETURNING id"""),
                {"id": uuid4(), "name": tenant},
            ).scalar_one()
            user_id = uuid4()
            db.execute(
                text("INSERT INTO users VALUES(:id,:login,:hash)"),
                {"id": user_id, "login": login, "hash": hasher.hash(password)},
            )
            db.execute(
                text("INSERT INTO memberships VALUES(:tenant,:user,:role)"),
                {"tenant": tenant_id, "user": user_id, "role": role},
            )
            db.execute(text("SELECT set_config('axi.tenant_id',:t,true)"), {"t": str(tenant_id)})
            from packages.providers.catalog import enabled

            for kind, model in enabled().items():
                db.execute(
                    text("""INSERT INTO provider_configurations VALUES(:t,:k,:k,:m)
                    ON CONFLICT(tenant_id,name) DO UPDATE SET model=excluded.model"""),
                    {"t": tenant_id, "k": kind, "m": model},
                )
            return str(tenant_id)
    finally:
        engine.dispose()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--tenant", required=True)
    p.add_argument("--login", required=True)
    p.add_argument(
        "--role", choices=["viewer", "operator", "approver", "admin"], default="operator"
    )
    args = p.parse_args()
    tenant_id = provision(
        Settings().database(migration=True),
        args.tenant,
        args.login,
        getpass.getpass("New password: "),
        args.role,
    )
    print("Tenant ID:", tenant_id)


if __name__ == "__main__":
    main()
