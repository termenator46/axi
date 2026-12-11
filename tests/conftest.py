import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

from apps.api.axi.admin import provision
from apps.api.axi.config import Settings
from apps.api.axi.main import create_app


@dataclass
class Lab:
    settings: Settings
    owner_url: str
    tenant: str
    other: str
    password: str

    def client(self, name="operator"):
        return TestClient(create_app(self.settings), client=(name, 49152))

    def login(self, client, role="operator"):
        res = client.post(
            "/v1/auth/login",
            json={"login": role, "password": self.password},
            headers={"X-AXI-Client": "1"},
        )
        assert res.status_code == 200, res.text
        return {"X-CSRF-Token": res.json()["csrf_token"]}

    @property
    def path(self):
        return f"/v1/tenants/{self.tenant}/runs"


def database_url(url, name):
    return make_url(url).set(database=name).render_as_string(hide_password=False)


@pytest.fixture(scope="session")
def lab():
    # Only a freshly created database is migrated or removed by this suite.
    settings = Settings()
    owner = os.environ.get("AXI_TEST_OWNER_URL") or settings.database(migration=True)
    app = os.environ.get("AXI_TEST_APP_URL") or settings.database()
    name = "axi_test_" + uuid4().hex
    admin = create_engine(owner, isolation_level="AUTOCOMMIT", hide_parameters=True)
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    try:
        owner_url = database_url(owner, name)
        engine = create_engine(owner_url)
        with engine.begin() as db:
            db.execute(text("CREATE EXTENSION vector"))
        engine.dispose()
        with pytest.MonkeyPatch.context() as mp:
            mp.setenv("AXI_DATABASE_URL", owner_url)
            command.upgrade(Config("alembic.ini"), "head")
        password = secrets.token_urlsafe(24)
        tenant = provision(owner_url, "Synthetic Lab", "operator", password, "operator")
        for login, role in [
            ("viewer", "viewer"),
            ("approver", "approver"),
            ("admin", "admin"),
            ("peer", "operator"),
        ]:
            provision(owner_url, "Synthetic Lab", login, password, role)
        other = provision(owner_url, "Second Lab", "outsider", password, "admin")
        yield Lab(
            Settings(
                database_url=database_url(app, name),
                redis_url=settings.cache(),
                environment="test",
                login_limit=100,
            ),
            owner_url,
            tenant,
            other,
            password,
        )
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()


@pytest.fixture
def signed(lab):
    with lab.client() as c:
        yield c, lab.login(c)


@pytest.fixture
def pay():
    import json

    return json.loads(Path("examples/payment-status.json").read_text())
