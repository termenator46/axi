import asyncio
import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import text

from packages.agents.policy import Limits, Options
from packages.agents.runtime import TERMINAL, event
from packages.knowledge.store import ingest, search, seed
from packages.providers.catalog import enabled

from .auth import CSRF_DOC, DB, Fault, Member, User
from .runs import owned
from .schemas import Input, Run
from .security import can_submit, digest
from .store import scope

router = APIRouter(prefix="/v1")
ROOT = "/tenants/{tenant_id}"


class Document(Input):
    title: str = Field(min_length=1, max_length=128)
    content: str = Field(min_length=1, max_length=60_000)
    collection: str = Field(pattern=r"^[a-z0-9_-]{1,48}$")
    format: Literal["txt", "md", "jsonl"] = "txt"
    chunk_words: int = Field(default=220, ge=40, le=350)


class Review(Input):
    approve: bool
    payload_hash: str = Field(pattern="^[0-9a-f]{64}$")


@router.get("/me")
async def me(db: DB, user: User) -> dict[str, Any]:
    rows = await db.execute(
        text(
            "SELECT t.id,t.name,m.role FROM memberships m JOIN tenants t ON t.id=m.tenant_id WHERE user_id=:u ORDER BY name"
        ),
        {"u": user},
    )
    return {"user_id": str(user), "tenants": [dict(r) for r in rows.mappings()]}


@router.get(ROOT + "/settings")
async def settings(tenant_id: UUID, db: DB, role: Member) -> dict[str, Any]:
    models = (
        await db.execute(
            text("SELECT name,model FROM provider_configurations WHERE tenant_id=:t ORDER BY name"),
            {"t": tenant_id},
        )
    ).mappings()
    return {
        "role": role,
        "providers": [dict(m) for m in models if enabled().get(m["name"]) == m["model"]],
        "defaults": Limits().model_dump(),
        "servers": [
            {"name": "axi-evidence", "transport": "SDK memory streams", "tools": Options().tools}
        ],
        "agents": {
            "planner": "Build a structured investigation plan.",
            "research": "Retrieve scoped passages by vector similarity.",
            "execution": "Read a registered synthetic API resource.",
            "report": "Assemble a report with exact source references.",
            "validation": "Check each observation against its source.",
            "supervisor": "Enforce graph dependencies, limits and approval state.",
        },
    }


@router.get(ROOT + "/runs")
async def recent(
    tenant_id: UUID,
    db: DB,
    user: User,
    role: Member,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Run]:
    rows = await db.execute(
        text("""SELECT * FROM workflow_runs WHERE tenant_id=:t AND (owner_id=:u OR :admin)
       ORDER BY created_at DESC,id LIMIT :l"""),
        {"t": tenant_id, "u": user, "admin": role == "admin", "l": limit},
    )
    return [Run.model_validate(dict(r)) for r in rows.mappings()]


@router.get(ROOT + "/runs/{run_id}/report")
async def report(tenant_id: UUID, run_id: UUID, db: DB, user: User, role: Member) -> dict[str, Any]:
    await owned(db, tenant_id, user, run_id, role)
    value = (
        await db.execute(text("SELECT report FROM workflow_runs WHERE id=:r"), {"r": run_id})
    ).scalar_one()
    if value is None:
        raise Fault(409, "report_pending")
    return dict(value)


@router.post(ROOT + "/runs/{run_id}/cancel", openapi_extra=CSRF_DOC)
async def cancel(tenant_id: UUID, run_id: UUID, db: DB, user: User, role: Member) -> dict[str, str]:
    if not can_submit(role):
        raise Fault(403, "cancellation_forbidden")
    await owned(db, tenant_id, user, run_id, role)
    row = await db.execute(
        text("""UPDATE workflow_runs SET status='CANCELLED',ended_at=now() WHERE id=:r
       AND status NOT IN ('COMPLETED','FAILED','CANCELLED') RETURNING id"""),
        {"r": run_id},
    )
    if not row.scalar_one_or_none():
        raise Fault(409, "run_terminal")
    await db.execute(text("UPDATE jobs SET status='done' WHERE run_id=:r"), {"r": run_id})
    await event(db, tenant_id, run_id, "run.cancelled", "cancel", {"actor": str(user)})
    return {"status": "CANCELLED"}


@router.get(ROOT + "/approvals")
async def approvals(tenant_id: UUID, db: DB, user: User, role: Member) -> list[dict[str, Any]]:
    rows = await db.execute(
        text("""SELECT a.run_id,a.payload_hash,r.objective,r.report FROM approvals a
       JOIN workflow_runs r ON r.id=a.run_id WHERE a.decision IS NULL AND r.status='AWAITING_APPROVAL'
       AND (r.owner_id=:u OR :reviewer) ORDER BY r.created_at LIMIT 50"""),
        {"u": user, "reviewer": role in {"admin", "approver"}},
    )
    return [dict(r) for r in rows.mappings()]


@router.post(ROOT + "/approvals/{run_id}", openapi_extra=CSRF_DOC)
async def review(
    tenant_id: UUID, run_id: UUID, body: Review, db: DB, user: User, role: Member
) -> dict[str, str]:
    if role not in {"admin", "approver"}:
        raise Fault(403, "reviewer_required")
    row = (
        (
            await db.execute(
                text("SELECT * FROM workflow_runs WHERE id=:r FOR UPDATE"), {"r": run_id}
            )
        )
        .mappings()
        .one_or_none()
    )
    if not row:
        raise Fault(404, "run_not_found")
    if row["owner_id"] == user:
        raise Fault(403, "independent_reviewer_required")
    if row["status"] != "AWAITING_APPROVAL":
        raise Fault(409, "approval_closed")
    opt = Options.model_validate(row["options"])
    if (datetime.now(UTC) - row["created_at"]).total_seconds() > opt.limits.seconds:
        raise Fault(409, "approval_expired")
    decision = "approved" if body.approve else "denied"
    changed = await db.execute(
        text("""UPDATE approvals SET actor=:u,decided_at=now(),decision=:d WHERE run_id=:r
        AND decision IS NULL AND payload_hash=:h RETURNING run_id"""),
        {"d": decision, "r": run_id, "u": user, "h": body.payload_hash},
    )
    if not changed.scalar_one_or_none():
        raise Fault(409, "approval_conflict")
    await db.execute(
        text(
            "UPDATE workflow_runs SET status=:s,ended_at=CASE WHEN :denied THEN now() ELSE NULL END WHERE id=:r"
        ),
        {"s": "RUNNING" if body.approve else "CANCELLED", "denied": not body.approve, "r": run_id},
    )
    await db.execute(
        text("UPDATE jobs SET status=:s WHERE run_id=:r"),
        {"s": "queued" if body.approve else "done", "r": run_id},
    )
    await event(
        db,
        tenant_id,
        run_id,
        "approval." + decision,
        "decision",
        {"actor": str(user), "payload_hash": body.payload_hash},
    )
    return {"decision": decision}


@router.get(ROOT + "/audit")
async def audit(tenant_id: UUID, db: DB, user: User, role: Member) -> list[dict[str, Any]]:
    rows = await db.execute(
        text("""SELECT e.run_id,e.seq,e.kind,e.created_at,e.details->>'agent' AS agent,
        e.details->>'tool' AS tool,e.details->>'code' AS code FROM workflow_events e JOIN workflow_runs r
        ON r.id=e.run_id WHERE (r.owner_id=:u OR :admin) ORDER BY e.created_at DESC,e.seq DESC LIMIT 100"""),
        {"u": user, "admin": role == "admin"},
    )
    return [dict(r) for r in rows.mappings()]


@router.get(ROOT + "/stats")
async def stats(tenant_id: UUID, db: DB, user: User, role: Member) -> dict[str, Any]:
    args = {"u": user, "a": role == "admin"}
    rows = await db.execute(
        text("SELECT status,count(*) FROM workflow_runs WHERE (owner_id=:u OR :a) GROUP BY status"),
        args,
    )
    counts = {r[0]: r[1] for r in rows}
    measures = await db.execute(
        text("""SELECT e.details FROM workflow_events e JOIN workflow_runs r ON e.run_id=r.id
        WHERE e.kind='stage.completed' AND (r.owner_id=:u OR :a)"""),
        args,
    )
    agents: dict[str, int] = {}
    tokens = 0
    known = 0
    unknown = 0
    cost = 0.0
    for (entry,) in measures:
        name = entry["agent"]
        agents[name] = agents.get(name, 0) + 1
        if name == "planner":
            data = entry["result"]
            if data.get("usage"):
                tokens += sum(data["usage"].values())
                known += 1
            if data.get("estimated_usd") is None:
                unknown += 1
            else:
                cost += float(data["estimated_usd"])
    return {
        "states": counts,
        "agents": agents,
        "tokens": tokens,
        "metered_calls": known,
        "estimated_usd": cost,
        "unpriced_calls": unknown,
    }


@router.post(ROOT + "/documents", openapi_extra=CSRF_DOC)
async def upload(tenant_id: UUID, body: Document, db: DB, role: Member) -> dict[str, Any]:
    if not can_submit(role):
        raise Fault(403, "upload_forbidden")
    if body.collection == "handbook":
        raise Fault(403, "reserved_collection")
    content = body.content
    if body.format == "jsonl":
        try:
            records = [json.loads(line) for line in content.splitlines() if line.strip()]
            if any(not isinstance(v, dict) for v in records):
                raise ValueError
            content = "\n".join(json.dumps(v, sort_keys=True, ensure_ascii=False) for v in records)
        except ValueError:
            raise Fault(422, "invalid_jsonl") from None
    if not content.strip() or "\x00" in content + body.title:
        raise Fault(422, "invalid_document")
    ids = await ingest(db, tenant_id, body.collection, body.title, content, body.chunk_words)
    return {"status": "indexed", "passages": ids}


@router.get(ROOT + "/documents")
async def documents(tenant_id: UUID, db: DB, role: Member) -> list[dict[str, Any]]:
    rows = await db.execute(
        text(
            "SELECT collection,title,version,bool_and(is_current) AS current,count(*) AS chunks FROM passages GROUP BY collection,title,version ORDER BY collection,title LIMIT 200"
        )
    )
    return [dict(r) for r in rows.mappings()]


@router.get(ROOT + "/search")
async def retrieve(
    tenant_id: UUID,
    db: DB,
    role: Member,
    q: Annotated[str, Query(min_length=1, max_length=1000)],
    collection: str = "handbook",
    version: str | None = None,
) -> list[dict[str, Any]]:
    if collection == "handbook":
        await seed(db, tenant_id)
    return await search(db, tenant_id, collection, q, 5, version)


@router.get(ROOT + "/runs/{run_id}/stream")
async def stream(
    tenant_id: UUID,
    run_id: UUID,
    request: Request,
    db: DB,
    user: User,
    role: Member,
    after: Annotated[int, Query(ge=0)] = 0,
) -> StreamingResponse:
    await owned(db, tenant_id, user, run_id, role)
    try:
        cursor = max(after, int(request.headers.get("last-event-id", "0")))
    except ValueError:
        raise Fault(422, "invalid_cursor") from None
    factory = request.app.state.factory
    token = digest(request.cookies["axi_session"])

    async def updates() -> AsyncIterator[str]:
        nonlocal cursor
        for _ in range(120):
            async with factory() as session, session.begin():
                await scope(session, tenant_id)
                access = (
                    await session.execute(
                        text("""SELECT r.status FROM workflow_runs r JOIN memberships m ON m.tenant_id=r.tenant_id
                    JOIN sessions s ON s.user_id=m.user_id WHERE r.id=:r AND s.expires_at>now() AND s.token_hash=:token
                    AND (r.owner_id=m.user_id OR m.role='admin')"""),
                        {"r": run_id, "token": token},
                    )
                ).scalar_one_or_none()
                if not access:
                    return
                batch = (
                    await session.execute(
                        text(
                            "SELECT seq,kind FROM workflow_events WHERE run_id=:r AND seq>:c ORDER BY seq LIMIT 100"
                        ),
                        {"r": run_id, "c": cursor},
                    )
                ).all()
            for seq, kind in batch:
                cursor = seq
                yield f"id: {seq}\ndata: {json.dumps({'seq': seq, 'kind': kind})}\n\n"
            if access in TERMINAL and len(batch) < 100:
                yield "event: end\ndata: {}\n\n"
                return
            if not batch:
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.75)

    return StreamingResponse(
        updates(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@router.post(ROOT + "/evaluations/{run_id}", openapi_extra=CSRF_DOC)
async def evaluate(
    tenant_id: UUID, run_id: UUID, db: DB, user: User, role: Member
) -> dict[str, Any]:
    from packages.evaluation.suite import paired

    if not can_submit(role):
        raise Fault(403, "evaluation_forbidden")
    run = await owned(db, tenant_id, user, run_id, role)
    if run.status != "COMPLETED" or run.provider != "demo":
        raise Fault(409, "completed_demo_run_required")
    r = (
        await db.execute(
            text("SELECT options,report,created_at,ended_at FROM workflow_runs WHERE id=:r"),
            {"r": run_id},
        )
    ).one()
    opts = Options.model_validate(r.options)
    if opts.collection != "handbook":
        raise Fault(422, "benchmark_collection_required")
    tool_names = list(
        (
            await db.execute(
                text(
                    "SELECT details->>'tool' FROM workflow_events WHERE run_id=:r AND kind='stage.completed' AND details->>'tool' IS NOT NULL"
                ),
                {"r": run_id},
            )
        ).scalars()
    )
    data = await paired(
        db,
        tenant_id,
        run.objective,
        opts,
        r.report,
        (r.ended_at - r.created_at).total_seconds() * 1000,
        tool_names,
    )
    data["run_id"] = str(run_id)
    await db.execute(
        text(
            "INSERT INTO evaluations(tenant_id,id,owner_id,result) VALUES(:t,:id,:u,CAST(:d AS jsonb))"
        ),
        {"t": tenant_id, "id": uuid4(), "u": user, "d": json.dumps(data)},
    )
    return data


@router.get(ROOT + "/evaluations")
async def benchmarks(tenant_id: UUID, db: DB, user: User, role: Member) -> list[dict[str, Any]]:
    rows = await db.execute(
        text(
            "SELECT result FROM evaluations WHERE owner_id=:u OR :admin ORDER BY created_at DESC LIMIT 100"
        ),
        {"u": user, "admin": role == "admin"},
    )
    return [dict(r) for r in rows.scalars()]
