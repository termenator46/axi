"""One tenant and one run per graph invocation; all durable transitions pass through Journal."""

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from time import monotonic
from typing import Any, TypedDict
from uuid import UUID

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt
from psycopg import AsyncConnection
from psycopg.rows import dict_row
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.api.axi.store import scope
from packages.agents.policy import Options, PolicyError
from packages.knowledge.store import seed
from packages.providers.catalog import plan
from packages.providers.contracts import ProviderError
from packages.telemetry.metrics import (
    COST,
    ERRORS,
    MODEL_TIME,
    POLICY,
    RETRIES,
    RUN_TIME,
    TOKENS,
    TOOL_TIME,
    span,
    stage,
)
from packages.tools.gateway import call_tool, validate_report

TERMINAL = {"FAILED", "COMPLETED", "CANCELLED"}


class State(TypedDict, total=False):
    objective: str
    checks: list[str]
    tasks: list[dict[str, Any]]
    documents: list[dict[str, Any]]
    records: list[dict[str, Any]]
    report: dict[str, Any]
    valid: bool


def fingerprint(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


async def event(
    db: AsyncSession, tenant: UUID, run: UUID, kind: str, key: str, details: dict[str, Any]
) -> None:
    await db.execute(
        text("SELECT id FROM workflow_runs WHERE id=:r AND tenant_id=:t FOR UPDATE"),
        {"r": run, "t": tenant},
    )
    await db.execute(
        text("""INSERT INTO workflow_events(tenant_id,run_id,seq,kind,step_key,details)
        SELECT :t,:r,coalesce(max(seq),0)+1,:kind,:key,CAST(:details AS jsonb) FROM workflow_events WHERE run_id=:r
        ON CONFLICT(run_id,step_key) WHERE step_key IS NOT NULL DO NOTHING"""),
        {"t": tenant, "r": run, "kind": kind, "key": key, "details": json.dumps(details)},
    )


class Journal:
    def __init__(
        self, factory: async_sessionmaker[AsyncSession], tenant: UUID, run: UUID, options: Options
    ) -> None:
        self.factory, self.tenant, self.run, self.options = factory, tenant, run, options

    async def state(self, db: AsyncSession, lock: bool = False) -> Any:
        await scope(db, self.tenant)
        return (
            (
                await db.execute(
                    text(
                        "SELECT * FROM workflow_runs WHERE id=:r" + (" FOR UPDATE" if lock else "")
                    ),
                    {"r": self.run},
                )
            )
            .mappings()
            .one()
        )

    async def step(
        self,
        name: str,
        status: str,
        action: Callable[[], Awaitable[dict[str, Any]]],
        tool: str | None = None,
        external: bool = False,
    ) -> dict[str, Any]:
        opt = self.options
        async with self.factory() as db, db.begin():
            run = await self.state(db, True)
            remaining = opt.limits.seconds - (datetime.now(UTC) - run["created_at"]).total_seconds()
            if run["status"] in TERMINAL:
                raise PolicyError("run_terminal")
            if remaining <= 0:
                raise PolicyError("deadline_exceeded")
            rows = (
                await db.execute(
                    text("SELECT step_key,details FROM workflow_events WHERE run_id=:r"),
                    {"r": self.run},
                )
            ).all()
            ledger = {r.step_key: r.details for r in rows if r.step_key}
            if name + ".done" in ledger:
                return dict(ledger[name + ".done"]["result"])
            if tool and tool not in opt.tools:
                raise PolicyError("tool_denied")
            if name + ".start" in ledger and external:
                raise PolicyError("model_outcome_unknown")
            if name + ".start" not in ledger:
                starts = [v for k, v in ledger.items() if k.endswith(".start")]
                if len(starts) >= opt.limits.iterations:
                    raise PolicyError("iteration_budget")
                if tool and sum(bool(v.get("tool")) for v in starts) >= opt.limits.tool_calls:
                    raise PolicyError("tool_budget")
            await event(
                db,
                self.tenant,
                self.run,
                "stage.started",
                name + ".start",
                {"agent": name, "tool": tool},
            )
            await db.execute(
                text("UPDATE workflow_runs SET status=:s WHERE id=:r"), {"s": status, "r": self.run}
            )
        start = monotonic()
        with stage(name):
            async with asyncio.timeout(remaining):
                result = await action()
        async with self.factory() as db, db.begin():
            current = await self.state(db, True)
            if current["status"] in TERMINAL:
                raise PolicyError("run_terminal")
            await event(
                db,
                self.tenant,
                self.run,
                "stage.completed",
                name + ".done",
                {
                    "agent": name,
                    "tool": tool,
                    "milliseconds": round((monotonic() - start) * 1000, 2),
                    "result": result,
                },
            )
        return result


async def execute(
    j: Journal, conn: AsyncConnection[Any], objective: str, provider: str, model: str
) -> None:
    opt = j.options

    async def planner(state: State) -> State:
        async def action() -> dict[str, Any]:
            if provider != "demo" and len(objective.encode()) + 1024 + 512 > opt.limits.tokens:
                raise PolicyError("token_budget")
            with MODEL_TIME.labels(provider).time(), span("model.plan"):
                result = await plan(provider, model, objective)
            if result.usage:
                TOKENS.labels(provider, "input").inc(result.usage.input_tokens)
                TOKENS.labels(provider, "output").inc(result.usage.output_tokens)
            if result.estimated_usd is not None:
                COST.labels(provider).inc(float(result.estimated_usd))
            if result.plan is None or not result.plan.checks:
                raise PolicyError("missing_plan")
            if (
                result.usage
                and result.usage.input_tokens + result.usage.output_tokens > opt.limits.tokens
            ):
                raise PolicyError("token_budget")
            return {
                "checks": result.plan.checks,
                "provider": provider,
                "model": model,
                "usage_source": "deterministic"
                if provider == "demo"
                else "provider"
                if result.usage
                else "unavailable",
                "currency": "USD",
                "usage": result.usage.model_dump() if result.usage else None,
                "estimated_usd": str(result.estimated_usd)
                if result.estimated_usd is not None
                else None,
            }

        r = await j.step("planner", "PLANNING", action, external=provider != "demo")
        return {"checks": r["checks"]}

    async def supervise(state: State) -> State:
        async def action() -> dict[str, Any]:
            tasks: list[dict[str, Any]] = [
                {"agent": "research", "tool": "search_documents", "depends_on": ["planner"]}
            ]
            if opt.scenario != "research":
                tasks.append(
                    {"agent": "execution", "tool": "get_test_resource", "depends_on": ["planner"]}
                )
            dependencies = [t["agent"] for t in tasks]
            tasks.append({"agent": "report", "tool": "generate_report", "depends_on": dependencies})
            if any(t["tool"] not in opt.tools for t in tasks):
                raise PolicyError("tool_denied")
            return {"tasks": tasks, "checks": state["checks"]}

        result = await j.step("supervisor", "PLANNING", action)
        return {"tasks": result["tasks"]}

    async def invoke(name: str, args: dict[str, Any]) -> Any:
        async with j.factory() as db, db.begin():
            await scope(db, j.tenant)
            if name == "search_documents" and opt.collection == "handbook":
                await seed(db, j.tenant)
            with TOOL_TIME.labels(name).time(), span("mcp." + name):
                return await call_tool(name, args, options=opt, db=db, tenant=j.tenant)

    async def research(state: State) -> State:
        async def action() -> dict[str, Any]:
            return {
                "items": await invoke(
                    "search_documents", {"query": objective + " " + state["checks"][0][:160]}
                )
            }

        r = await j.step("research", "RUNNING", action, "search_documents")
        return {"documents": r["items"]}

    async def observe(state: State) -> State:
        async def action() -> dict[str, Any]:
            return {
                "items": await invoke("get_test_resource", {"record": opt.scenario})
                if opt.scenario != "research"
                else []
            }

        r = await j.step(
            "execution",
            "RUNNING",
            action,
            "get_test_resource" if opt.scenario != "research" else None,
        )
        return {"records": r["items"]}

    async def compose(state: State) -> State:
        async def action() -> dict[str, Any]:
            return {
                "report": await invoke(
                    "generate_report",
                    {
                        "objective": objective,
                        "evidence": state.get("records", []) + state["documents"],
                    },
                )
            }

        r = await j.step("report", "RUNNING", action, "generate_report")
        return {"report": r["report"]}

    async def validate(state: State) -> State:
        async def action() -> dict[str, Any]:
            if not validate_report(state["report"], state.get("records", []) + state["documents"]):
                raise PolicyError("insufficient_evidence")
            return {"valid": True}

        r = await j.step("validation", "VALIDATING", action)
        return {"valid": r["valid"]}

    async def review(state: State) -> State:
        if not opt.deliver:
            return {}
        h = fingerprint(state["report"])
        async with j.factory() as db, db.begin():
            row = await j.state(db, True)
            if row["status"] in TERMINAL:
                raise PolicyError("run_terminal")
            await db.execute(
                text(
                    "INSERT INTO approvals(tenant_id,run_id,payload_hash) VALUES(:t,:r,:h) ON CONFLICT DO NOTHING"
                ),
                {"t": j.tenant, "r": j.run, "h": h},
            )
            a = (
                await db.execute(
                    text("SELECT decision,payload_hash FROM approvals WHERE run_id=:r"),
                    {"r": j.run},
                )
            ).one()
            if a.payload_hash != h:
                raise PolicyError("approval_payload_changed")
            if a.decision == "approved":
                await db.execute(
                    text(
                        "INSERT INTO deliveries VALUES(:t,:r,CAST(:p AS jsonb),now()) ON CONFLICT DO NOTHING"
                    ),
                    {"t": j.tenant, "r": j.run, "p": json.dumps(state["report"])},
                )
                await event(
                    db, j.tenant, j.run, "report.delivered", "delivery", {"payload_hash": h}
                )
                return {}
            if a.decision == "denied":
                raise PolicyError("approval_denied")
            await db.execute(
                text(
                    "UPDATE workflow_runs SET status='AWAITING_APPROVAL',report=CAST(:p AS jsonb) WHERE id=:r"
                ),
                {"r": j.run, "p": json.dumps(state["report"])},
            )
            await event(
                db,
                j.tenant,
                j.run,
                "approval.requested",
                "review",
                {"payload_hash": h, "destination": "local reviewed-report inbox"},
            )
        interrupt({"payload_hash": h})
        # A resume is accepted only if the API has already committed a corresponding decision.
        raise PolicyError("approval_missing")

    graph = StateGraph(State)
    for name, fn in [
        ("planner", planner),
        ("supervisor", supervise),
        ("research", research),
        ("execution", observe),
        ("compose", compose),
        ("validation", validate),
        ("review", review),
    ]:
        graph.add_node(name, fn)
    graph.add_edge(START, "planner")
    graph.add_edge("planner", "supervisor")
    graph.add_edge("supervisor", "research")
    if opt.scenario == "research":
        graph.add_edge("research", "compose")
    else:
        graph.add_edge("supervisor", "execution")
        graph.add_edge(["research", "execution"], "compose")
    graph.add_edge("compose", "validation")
    graph.add_edge("validation", "review")
    graph.add_edge("review", END)
    compiled = graph.compile(checkpointer=AsyncPostgresSaver(conn))
    from langchain_core.runnables import RunnableConfig

    config = RunnableConfig(
        configurable={"thread_id": str(j.run)}, recursion_limit=32, max_concurrency=2
    )
    snapshot = await compiled.aget_state(config)
    initial: Any = {"objective": objective} if not snapshot.values else None
    if any(t.interrupts for t in snapshot.tasks):
        initial = Command(resume=True)
    if snapshot.next or not snapshot.values:
        await compiled.ainvoke(initial, config)
    final = await compiled.aget_state(config)
    async with j.factory() as db, db.begin():
        row = await j.state(db, True)
        if row["status"] in TERMINAL:
            return
        args = {"r": j.run, "t": j.tenant}
        if final.next:
            # An approver may already have acted before this checkpoint was flushed.
            decision = (
                await db.execute(text("SELECT decision FROM approvals WHERE run_id=:r"), args)
            ).scalar_one_or_none()
            await db.execute(
                text("UPDATE jobs SET status=:s WHERE run_id=:r"),
                {**args, "s": "queued" if decision else "waiting"},
            )
        else:
            await db.execute(
                text(
                    "UPDATE workflow_runs SET status='COMPLETED', report=CAST(:p AS jsonb),ended_at=now() WHERE id=:r"
                ),
                {**args, "p": json.dumps(final.values["report"])},
            )
            await db.execute(text("UPDATE jobs SET status='done' WHERE run_id=:r"), args)
            RUN_TIME.observe((datetime.now(UTC) - row["created_at"]).total_seconds())
            await event(
                db,
                j.tenant,
                j.run,
                "run.completed",
                "finish",
                {"grounded": bool(final.values["valid"])},
            )


async def work_one(
    factory: async_sessionmaker[AsyncSession], dsn: str, tenant: UUID, run: UUID
) -> bool:
    from sqlalchemy.engine import make_url

    url = make_url(dsn).set(drivername="postgresql").render_as_string(hide_password=False)
    async with await AsyncConnection.connect(
        url, autocommit=True, row_factory=dict_row, prepare_threshold=0
    ) as conn:
        cursor = await conn.execute(
            "SELECT pg_try_advisory_lock(hashtextextended(%s,1)) AS locked", (str(run),)
        )
        lock = await cursor.fetchone()
        if not lock or not lock["locked"]:
            return False
        await conn.execute("SET search_path TO axi_graph,public")
        await conn.execute("SELECT set_config('axi.thread',%s,false)", (str(run),))
        async with factory() as db, db.begin():
            await scope(db, tenant)
            row = (
                (
                    await db.execute(
                        text("""SELECT r.*, p.model, j.attempts, j.status AS job_status FROM workflow_runs r JOIN jobs j ON j.run_id=r.id
                JOIN provider_configurations p ON (p.tenant_id,p.name)=(r.tenant_id,r.provider) WHERE r.id=:r"""),
                        {"r": run},
                    )
                )
                .mappings()
                .one()
            )
            if row["status"] in TERMINAL or row["job_status"] not in {
                "queued",
                "prepared",
                "waiting",
            }:
                return False
        options = Options.model_validate(row["options"])
        journal = Journal(factory, tenant, run, options)
        try:
            if (datetime.now(UTC) - row["created_at"]).total_seconds() > options.limits.seconds:
                raise PolicyError("deadline_exceeded")
            async with factory() as db, db.begin():
                await scope(db, tenant)
                trace_fields = (
                    await db.execute(
                        text("SELECT details FROM workflow_events WHERE run_id=:r AND seq=1"),
                        {"r": run},
                    )
                ).scalar_one()
            with span("workflow.execute", trace_fields):
                await execute(journal, conn, row["objective"], row["provider"], row["model"])
        except Exception as exc:
            code = (
                exc.args[0]
                if isinstance(exc, (PolicyError, ProviderError))
                else "deadline_exceeded"
                if isinstance(exc, TimeoutError)
                else "execution_error"
            )
            import logging

            logging.getLogger("axi.worker").warning(
                "Workflow failure: %s (%s)", code, type(exc).__name__
            )
            ERRORS.labels(str(code)).inc()
            if isinstance(exc, PolicyError):
                POLICY.labels(str(code)).inc()
            retry = code == "execution_error" and row["attempts"] < options.limits.retries
            if retry:
                RETRIES.inc()
            async with factory() as db, db.begin():
                current = await journal.state(db, True)
                if current["status"] in TERMINAL:
                    return True
                await db.execute(
                    text("UPDATE jobs SET status=:s,attempts=attempts+1 WHERE run_id=:r"),
                    {"s": "queued" if retry else "failed", "r": run},
                )
                await db.execute(
                    text(
                        "UPDATE workflow_runs SET status=:s,ended_at=CASE WHEN :last THEN now() ELSE NULL END WHERE id=:r"
                    ),
                    {"s": "RETRYING" if retry else "FAILED", "last": not retry, "r": run},
                )
                await event(
                    db,
                    tenant,
                    run,
                    "run.retrying" if retry else "run.failed",
                    "error." + str(row["attempts"]),
                    {"code": code},
                )
        return True
