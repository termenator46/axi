import json
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Header, Query, Response
from sqlalchemy import text

from packages.telemetry.metrics import carrier

from .auth import CSRF_DOC, DB, Fault, Member, User
from .schemas import Event, NewRun, Run
from .security import can_submit, digest

router = APIRouter(prefix="/v1/tenants/{tenant_id}/runs", tags=["workflows"])
Key = Annotated[
    str,
    Header(alias="Idempotency-Key", min_length=1, max_length=128, pattern=r"^[A-Za-z0-9._:-]+$"),
]


async def owned(db: DB, tenant: UUID, user: UUID, run: UUID, role: str) -> Run:
    row = (
        (
            await db.execute(
                text("""
        SELECT * FROM workflow_runs WHERE tenant_id=:t AND id=:r AND (owner_id=:u OR :admin)
    """),
                {"t": tenant, "r": run, "u": user, "admin": role == "admin"},
            )
        )
        .mappings()
        .one_or_none()
    )
    if row is None:
        raise Fault(404, "run_not_found")
    return Run.model_validate(dict(row))


@router.post(
    "",
    response_model=Run,
    openapi_extra=CSRF_DOC,
    status_code=202,
    responses={200: {"model": Run}, 409: {"description": "Key conflict"}},
)
async def submit(
    tenant_id: UUID, body: NewRun, key: Key, db: DB, user: User, role: Member, response: Response
) -> Run:
    if not can_submit(role):
        raise Fault(403, "submission_forbidden")
    from packages.agents.policy import Options
    from packages.providers.catalog import enabled

    canonical = (
        body.model_dump_json(exclude={"options"})
        if body.options == Options()
        else body.model_dump_json()
    )
    args = {"t": tenant_id, "u": user, "key": key, "fp": digest(canonical)}
    lock_key = f"{tenant_id}/{user}/{key}"
    await db.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key": lock_key}
    )
    prior = (
        await db.execute(
            text("""
        SELECT run_id,fingerprint FROM idempotency_records WHERE tenant_id=:t AND owner_id=:u AND key=:key
    """),
            args,
        )
    ).one_or_none()
    if prior:
        if prior.fingerprint != args["fp"]:
            raise Fault(409, "idempotency_conflict")
        response.status_code = 200
        return await owned(db, tenant_id, user, prior.run_id, role)
    if body.provider not in enabled():
        raise Fault(422, "provider_disabled")
    available = (
        await db.execute(
            text(
                "SELECT 1 FROM provider_configurations WHERE tenant_id=:t AND name=:p AND model=:m"
            ),
            {"t": tenant_id, "p": body.provider, "m": enabled()[body.provider]},
        )
    ).scalar()
    if not available:
        raise Fault(422, "provider_not_provisioned")
    run_id = uuid4()
    await db.execute(
        text("""INSERT INTO workflow_runs(id,tenant_id,owner_id,objective,provider,status,options)
        VALUES(:r,:t,:u,:objective,:provider,'CREATED',CAST(:opts AS jsonb))"""),
        {
            **args,
            "r": run_id,
            "objective": body.objective,
            "provider": body.provider,
            "opts": body.options.model_dump_json(),
        },
    )
    await db.execute(
        text("INSERT INTO jobs(id,tenant_id,run_id,status) VALUES(:j,:t,:r,'queued')"),
        {"j": uuid4(), "t": tenant_id, "r": run_id},
    )
    await db.execute(
        text(
            "INSERT INTO workflow_events(tenant_id,run_id,seq,kind,details) VALUES(:t,:r,1,'run.created',CAST(:trace AS jsonb))"
        ),
        {"t": tenant_id, "r": run_id, "trace": json.dumps(carrier())},
    )
    await db.execute(
        text("INSERT INTO idempotency_records VALUES(:t,:u,:key,:fp,:r)"), {**args, "r": run_id}
    )
    return await owned(db, tenant_id, user, run_id, role)


@router.get("/{run_id}")
async def get_run(tenant_id: UUID, run_id: UUID, db: DB, user: User, role: Member) -> Run:
    return await owned(db, tenant_id, user, run_id, role)


@router.get("/{run_id}/events")
async def events(
    tenant_id: UUID,
    run_id: UUID,
    db: DB,
    user: User,
    role: Member,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[Event]:
    await owned(db, tenant_id, user, run_id, role)
    rows = (
        await db.execute(
            text("""SELECT seq, kind, details, created_at FROM workflow_events
        WHERE tenant_id=:t AND run_id=:r AND seq>:after ORDER BY seq LIMIT :limit"""),
            {"t": tenant_id, "r": run_id, "after": after, "limit": limit},
        )
    ).mappings()
    return [Event.model_validate(dict(row)) for row in rows]
