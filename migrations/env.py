from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from apps.api.axi.config import Settings

engine = create_engine(Settings().database(migration=True), poolclass=NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, transactional_ddl=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
