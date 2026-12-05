"""Async Postgres pool lifecycle and idempotent app/checkpoint schema setup."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.resources import files

from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from disputedesk.config import Settings, get_settings


@asynccontextmanager
async def open_pool(settings: Settings | None = None) -> AsyncIterator[AsyncConnectionPool]:
    """Open explicitly and close reliably; migrations require autocommit."""
    settings = settings or get_settings()
    # Adapted from https://www.psycopg.org/psycopg3/docs/advanced/pool.html — async lifecycle.
    pool = AsyncConnectionPool(
        settings.database_url.get_secret_value(),
        open=False,
        min_size=1,
        max_size=5,
        timeout=10,
        kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0},
    )
    try:
        await pool.open(wait=True, timeout=10)
        yield pool
    finally:
        await pool.close()


async def init_db(settings: Settings | None = None) -> None:
    """Create application tables and run the real LangGraph checkpoint migrations."""
    schema = files("disputedesk").joinpath("db_schema.sql").read_text(encoding="utf-8")
    async with open_pool(settings) as pool:
        async with pool.connection() as connection:
            async with connection.transaction():
                await connection.execute(schema, prepare=False)
        # Adapted from https://reference.langchain.com/python/langgraph/checkpoint/postgres
        # — explicit checkpoint setup using an autocommit pool.
        await AsyncPostgresSaver(pool).setup()
