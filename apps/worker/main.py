"""Prepare queued intakes. Network model calls and multi-agent execution are outside this worker."""

import asyncio
import json
import logging

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.api.axi.config import Settings
from apps.api.axi.store import scope, sessions_for
from packages.providers.contracts import Request
from packages.providers.demo import DemoProvider


async def prepare_batch(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as db:
        tenants = (await db.execute(text("SELECT id FROM tenants ORDER BY id"))).scalars().all()
    prepared = 0
    for tenant in tenants:
        async with factory() as db, db.begin():
            await scope(db, tenant)
            row = (
                await db.execute(
                    text("""SELECT j.id, j.run_id, r.objective FROM jobs j
                JOIN workflow_runs r ON (r.tenant_id,r.id)=(j.tenant_id,j.run_id)
                WHERE j.tenant_id=:t AND j.status='queued'
                ORDER BY j.created_at,j.id LIMIT 1 FOR UPDATE OF j SKIP LOCKED"""),
                    {"t": tenant},
                )
            ).one_or_none()
            if row is None:
                continue
            result = await DemoProvider().plan(Request(objective=row.objective))
            await db.execute(
                text("""INSERT INTO workflow_events(tenant_id,run_id,seq,kind,details)
                VALUES(:t,:r,2,'intake.prepared',CAST(:details AS jsonb))"""),
                {
                    "t": tenant,
                    "r": row.run_id,
                    "details": json.dumps(
                        {
                            "model": "demo-v1",
                            "checks": result.plan.checks if result.plan else [],
                            "input_tokens": result.usage.input_tokens if result.usage else None,
                            "output_tokens": result.usage.output_tokens if result.usage else None,
                            "estimated_usd": str(result.estimated_usd)
                            if result.estimated_usd is not None
                            else None,
                        }
                    ),
                },
            )
            await db.execute(text("UPDATE jobs SET status='prepared' WHERE id=:j"), {"j": row.id})
            prepared += 1
    return prepared


async def main() -> None:
    settings = Settings()
    factory = sessions_for(settings)
    cache = Redis.from_url(settings.cache(), socket_timeout=2, socket_connect_timeout=2)
    try:
        while True:
            count = await prepare_batch(factory)
            await cache.set("axi:worker:heartbeat", "ready", ex=60)
            if count:
                logging.getLogger("axi.worker").info(
                    json.dumps({"event": "batch.prepared", "count": count})
                )
            await asyncio.sleep(settings.worker_poll_seconds)
    finally:
        await cache.aclose()
        await factory.kw["bind"].dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
