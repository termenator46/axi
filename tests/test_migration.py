from uuid import uuid4

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

from tests.conftest import database_url


def test_empty_database_roundtrip(lab, monkeypatch):
    name = "axi_migration_" + uuid4().hex
    owner = create_engine(lab.owner_url, isolation_level="AUTOCOMMIT")
    with owner.connect() as db:
        db.execute(text(f'CREATE DATABASE "{name}"'))
    url = database_url(lab.owner_url, name)
    monkeypatch.setenv("AXI_DATABASE_URL", url)
    eng = create_engine(url)
    try:
        config = Config("alembic.ini")
        command.upgrade(config, "head")
        expected = set(inspect(eng).get_table_names())
        assert {
            "roles",
            "memberships",
            "idempotency_records",
            "workflow_events",
            "sessions",
        } <= expected
        command.downgrade(config, "base")
        assert set(inspect(eng).get_table_names()) == {"alembic_version"}
        command.upgrade(config, "head")
        assert set(inspect(eng).get_table_names()) == expected
    finally:
        eng.dispose()
        with owner.connect() as db:
            db.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        owner.dispose()
