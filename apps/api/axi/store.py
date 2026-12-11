from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .config import Settings


def sessions_for(settings: Settings) -> async_sessionmaker[AsyncSession]:
    engine = create_async_engine(
        settings.database(),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
    from packages.telemetry.metrics import instrument_db

    instrument_db(engine.sync_engine)
    return async_sessionmaker(engine, expire_on_commit=False)


async def scope(db: AsyncSession, tenant: UUID) -> None:
    await db.execute(
        text("SELECT set_config('axi.tenant_id', :tenant, true)"), {"tenant": str(tenant)}
    )
