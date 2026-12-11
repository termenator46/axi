"""Claim durable investigation jobs and advance their checkpointed graphs."""
import asyncio
import json
import logging
import socket

from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from apps.api.axi.config import Settings
from apps.api.axi.store import scope, sessions_for


async def prepare_batch(factory: async_sessionmaker[AsyncSession]) -> int:
    from packages.agents.runtime import work_one

    async with factory() as db:
        tenants = (await db.execute(text("SELECT id FROM tenants ORDER BY id"))).scalars().all()
    from packages.telemetry.metrics import QUEUE

    candidates = 0
    count = 0
    dsn = factory.kw["bind"].url.render_as_string(hide_password=False)
    for tenant in tenants:
        async with factory() as db, db.begin():
            await scope(db, tenant)
            rows = (
                (
                    await db.execute(
                        text("""
                SELECT j.run_id FROM jobs j JOIN workflow_runs r ON r.id=j.run_id
                WHERE j.tenant_id=:t AND (j.status IN ('queued','prepared') OR
                (j.status='waiting' AND now()>r.created_at+make_interval(secs=>coalesce((r.options->'limits'->>'seconds')::int,240))))
                ORDER BY j.created_at,j.id LIMIT 8"""),
                        {"t": tenant},
                    )
                )
                .scalars()
                .all()
            )
        candidates += len(rows)
        for run in rows:
            count += int(await work_one(factory, dsn, tenant, run))
    QUEUE.set(candidates)
    return count


async def main() -> None:
    from prometheus_client import start_http_server

    from packages.telemetry.metrics import configure

    configure("axi-worker")
    start_http_server(9101)
    settings = Settings()
    factory = sessions_for(settings)
    cache = Redis.from_url(
        settings.cache(),
        socket_timeout=2,
        socket_connect_timeout=2,
    )
    logger = logging.getLogger("axi.worker")
    heartbeat_key = "axi:worker:heartbeat:" + socket.gethostname()

    async def heartbeat() -> None:
        failures = 0
        max_failures = 5

        while True:
            try:
                await cache.set(heartbeat_key, "ready", ex=60)

                if failures:
                    logger.info(
                        json.dumps({"event": "heartbeat.recovered"})
                    )

                failures = 0

            except (RedisConnectionError, RedisTimeoutError) as exc:
                failures += 1

                logger.warning(
                    json.dumps(
                        {
                            "event": "heartbeat.connection_failed",
                            "attempt": failures,
                            "max_attempts": max_failures,
                            "error_type": type(exc).__name__,
                        }
                    )
                )

                if failures >= max_failures:
                    logger.error(
                        json.dumps({"event": "heartbeat.retry_exhausted"})
                    )
                    raise

                await asyncio.sleep(min(2 ** (failures - 1), 8))
                continue

            await asyncio.sleep(15)

    async def poll() -> None:
        while True:
            count = await prepare_batch(factory)
            if count:
                logger.info(
                    json.dumps({"event": "batch.processed", "count": count})
                )
            await asyncio.sleep(settings.worker_poll_seconds)

    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(heartbeat())
            group.create_task(poll())
    finally:
        await cache.aclose()
        await factory.kw["bind"].dispose()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    asyncio.run(main())
