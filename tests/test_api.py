import asyncio
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import create_engine, text

from apps.api.axi.security import digest
from apps.api.axi.store import sessions_for
from apps.worker.main import prepare_batch


def create(client, path, headers, data, key=None):
    return client.post(path, headers={**headers, "Idempotency-Key": key or uuid4().hex}, json=data)


def test_health_and_docs(signed):
    c, _ = signed
    assert c.get("/health/live").json() == {"status": "alive"}
    ready = c.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["pgvector"]
    assert c.get("/docs").status_code == 200
    assert "/v1/auth/login" in c.get("/openapi.json").json()["paths"]


def test_session_and_csrf(lab, pay):
    with lab.client("session") as c:
        h = lab.login(c)
        cookie = c.cookies.get("axi_session")
        assert create(c, lab.path, {}, pay).status_code == 403
        assert c.post("/v1/auth/logout", headers=h).status_code == 204
        c.cookies.set("axi_session", cookie)
        assert create(c, lab.path, h, pay).status_code == 401


def test_auth_errors_and_expiry(lab, pay):
    with lab.client("expiry") as c:
        assert (
            c.post("/v1/auth/login", json={"login": "operator", "password": "bad"}).status_code
            == 403
        )
        res = c.post(
            "/v1/auth/login",
            headers={"X-AXI-Client": "1"},
            json={"login": "operator", "password": "bad"},
        )
        assert res.status_code == 401 and "bad" not in res.text
        h = lab.login(c)
        eng = create_engine(lab.owner_url)
        with eng.begin() as db:
            db.execute(
                text("UPDATE sessions SET expires_at=now() WHERE token_hash=:h"),
                {"h": digest(c.cookies["axi_session"])},
            )
        eng.dispose()
        assert create(c, lab.path, h, pay).status_code == 401


@pytest.mark.parametrize("role", ["viewer", "approver"])
def test_role_cannot_submit(lab, pay, role):
    with lab.client(role) as c:
        assert create(c, lab.path, lab.login(c, role), pay).status_code == 403


def test_owner_and_tenant_boundaries(signed, lab, pay):
    c, h = signed
    res = create(c, lab.path, h, pay)
    assert res.status_code == 202, res.text
    path = lab.path + "/" + res.json()["id"]
    assert c.get(path).json()["objective"] == pay["objective"]
    for user, status in [("peer", 404), ("outsider", 404), ("admin", 200)]:
        with lab.client(user) as other:
            lab.login(other, user)
            assert other.get(path).status_code == status
            assert other.get(path + "/events").status_code == status
    assert c.get(path.replace(lab.tenant, lab.other)).status_code == 404


def test_pagination_and_validation(signed, lab, pay):
    c, h = signed
    assert create(c, lab.path, h, {"objective": "   "}).status_code == 422
    assert create(c, lab.path, h, {**pay, "provider": "openai"}).status_code == 422
    assert create(c, lab.path, h, {**pay, "tenant_id": lab.other}).status_code == 422
    assert c.post(lab.path, json=pay, headers=h).status_code == 422
    path = lab.path + "/" + create(c, lab.path, h, pay).json()["id"]
    assert c.get(path + "/events?limit=101").status_code == 422
    assert c.get(path + "/events?after=100").json() == []
    assert c.get(path + "/events?limit=1").json()[0]["kind"] == "run.created"


def test_concurrent_idempotency(signed, lab, pay):
    c, h = signed
    key = uuid4().hex
    with ThreadPoolExecutor(8) as pool:
        responses = list(pool.map(lambda _: create(c, lab.path, h, pay, key), range(8)))
    assert sorted(r.status_code for r in responses) == [200] * 7 + [202]
    assert len({r.json()["id"] for r in responses}) == 1
    assert create(c, lab.path, h, {"objective": "different"}, key).status_code == 409
    eng = create_engine(lab.owner_url)
    with eng.connect() as db:
        rid = responses[0].json()["id"]
        for table in ["jobs", "workflow_events", "idempotency_records"]:
            assert (
                db.execute(
                    text(f"SELECT count(*) FROM {table} WHERE run_id=:r"), {"r": rid}
                ).scalar()
                == 1
            )
    eng.dispose()


def test_persistence_worker_restart(signed, lab, pay):
    c, h = signed
    rid = create(c, lab.path, h, pay).json()["id"]

    async def drain():
        factory = sessions_for(lab.settings)
        try:
            while sum(await asyncio.gather(prepare_batch(factory), prepare_batch(factory))):
                pass
        finally:
            await factory.kw["bind"].dispose()

    asyncio.run(drain())
    asyncio.run(drain())
    with lab.client("restart") as fresh:
        lab.login(fresh)
        path = lab.path + "/" + rid
        assert fresh.get(path).json()["status"] == "COMPLETED"
        events = fresh.get(path + "/events").json()
        assert events[0]["kind"] == "run.created" and events[-1]["kind"] == "run.completed"
        assert sum(e["kind"] == "stage.completed" for e in events) == 6


def test_database_rls(signed, lab, pay):
    c, h = signed
    rid = create(c, lab.path, h, pay).json()["id"]
    eng = create_engine(lab.settings.database())
    with eng.begin() as db:
        assert not db.execute(
            text("SELECT rolsuper OR rolbypassrls FROM pg_roles WHERE rolname=current_user")
        ).scalar_one()
        for tenant, expected in [(None, 0), (lab.other, 0), (lab.tenant, 1)]:
            if tenant:
                db.execute(text("SELECT set_config('axi.tenant_id',:t,true)"), {"t": tenant})
            assert (
                db.execute(
                    text("SELECT count(*) FROM workflow_runs WHERE id=:id"), {"id": rid}
                ).scalar()
                == expected
            )
    eng.dispose()


def test_login_throttle(lab):
    from fastapi.testclient import TestClient

    from apps.api.axi.main import create_app

    with TestClient(
        create_app(lab.settings.model_copy(update={"login_limit": 1})), client=(uuid4().hex, 6000)
    ) as c:
        req = {"headers": {"X-AXI-Client": "1"}, "json": {"login": "absent", "password": "invalid"}}
        assert c.post("/v1/auth/login", **req).status_code == 401
        assert c.post("/v1/auth/login", **req).status_code == 429


def test_submission_rollback(signed, lab, pay, monkeypatch):
    from apps.api.axi import runs
    from apps.api.axi.auth import Fault

    key = uuid4().hex

    async def fail_after_writes(*args):
        raise Fault(503, "simulated_interruption")

    c, h = signed
    unique = {**pay, "objective": "Rollback " + key}
    with monkeypatch.context() as mp:
        mp.setattr(runs, "owned", fail_after_writes)
        assert create(c, lab.path, h, unique, key).status_code == 503
    eng = create_engine(lab.owner_url)
    with eng.connect() as db:
        assert (
            db.execute(
                text("SELECT count(*) FROM workflow_runs WHERE objective=:o"),
                {"o": unique["objective"]},
            ).scalar()
            == 0
        )
        assert (
            db.execute(
                text("SELECT count(*) FROM idempotency_records WHERE key=:k"), {"k": key}
            ).scalar()
            == 0
        )
    eng.dispose()
    assert create(c, lab.path, h, unique, key).status_code == 202


def test_login_rotation_and_cookie_flags(lab):
    with lab.client("rotate") as c:
        res = c.post(
            "/v1/auth/login",
            json={"login": "operator", "password": lab.password},
            headers={"X-AXI-Client": "1"},
        )
        cookie = res.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=strict" in cookie
        previous = c.cookies["axi_session"]
        lab.login(c)
        assert c.cookies["axi_session"] != previous
        with lab.client("stale") as stale:
            stale.cookies.set("axi_session", previous)
            assert stale.get(lab.path + "/" + str(uuid4())).status_code == 401


def test_redis_unavailable_fails_closed(lab):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from apps.api.axi.main import create_app

    settings = lab.settings.model_copy(update={"redis_url": SecretStr("redis://127.0.0.1:1/0")})
    with TestClient(create_app(settings)) as c:
        assert c.get("/health/live").status_code == 200
        assert c.get("/health/ready").status_code == 503
        res = c.post(
            "/v1/auth/login",
            json={"login": "operator", "password": lab.password},
            headers={"X-AXI-Client": "1"},
        )
        assert res.status_code == 503 and "set-cookie" not in res.headers


def test_revoked_membership_denies_existing_session(lab):
    from apps.api.axi.admin import provision

    login = "revoke-" + uuid4().hex
    provision(lab.owner_url, "Synthetic Lab", login, lab.password, "viewer")
    eng = create_engine(lab.owner_url)
    with lab.client("revoked") as client:
        lab.login(client, login)
        with eng.begin() as db:
            db.execute(
                text(
                    "DELETE FROM memberships WHERE tenant_id=:t AND user_id=(SELECT id FROM users WHERE login=:login)"
                ),
                {"t": lab.tenant, "login": login},
            )
        assert client.get(lab.path + "/" + str(uuid4())).status_code == 404
    eng.dispose()


def test_api_error_envelope(lab):
    with lab.client("errors") as c:
        for path, code in [("/does-not-exist", 404), ("/v1/auth/login", 405)]:
            res = c.get(path)
            assert res.status_code == code
            assert res.json()["error"]["request_id"] == res.headers["X-Request-ID"]


def test_documented_auth_contract(signed, lab):
    c, _ = signed
    doc = c.get("/openapi.json").json()
    assert doc["components"]["securitySchemes"]["SessionCookie"]["in"] == "cookie"
    submit = doc["paths"]["/v1/tenants/{tenant_id}/runs"]["post"]
    assert {"SessionCookie": []} in submit["security"]
    headers = [p["name"] for p in submit["parameters"] if p["in"] == "header" and p["required"]]
    assert {"X-CSRF-Token", "Idempotency-Key"} <= set(headers)


def test_keys_are_scoped_to_caller(signed, lab, pay):
    c, h = signed
    key = uuid4().hex
    mine = create(c, lab.path, h, pay, key)
    with lab.client("peer-key") as other:
        theirs = create(other, lab.path, lab.login(other, "peer"), pay, key)
    assert mine.status_code == theirs.status_code == 202
    assert mine.json()["id"] != theirs.json()["id"]
