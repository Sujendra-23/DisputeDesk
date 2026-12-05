"""Event unit tests and an opt-in integration test against real Postgres."""

import asyncio
from uuid import uuid4

import pytest

from disputedesk.db import open_pool
from disputedesk.events import (
    EventBuffer,
    buffered_events,
    current_events,
    emit,
    event_run,
    flush_current,
)


def test_events_are_masked_before_buffering() -> None:
    buffer = EventBuffer(thread_id="unit-test-run")
    token = current_events.set(buffer)
    try:
        event = emit("test.event", {"text": "4111111111111111", "nested": {"cvv": 123}})
        assert event.thread_id == "unit-test-run"
        assert event.payload == {"text": "•••• 1111", "nested": {"cvv": "[REDACTED]"}}
        assert buffered_events() == [event]
        assert event.ts.tzinfo is not None
    finally:
        current_events.reset(token)


async def test_flush_without_active_run_is_safe() -> None:
    await flush_current()


@pytest.mark.postgres
async def test_events_queryable_before_run_ends() -> None:
    """Real writes are visible to another connection while event_run is still open."""
    thread_id = "phase0-event-test-" + uuid4().hex
    async with open_pool() as pool:
        async with event_run(thread_id, pool) as buffer:
            emit("test.incremental", {"card": "4111111111111111"})
            await asyncio.gather(flush_current(), flush_current())
            async with pool.connection() as connection:
                cursor = await connection.execute(
                    "SELECT type, payload FROM run_events WHERE thread_id = %s ORDER BY id",
                    (thread_id,),
                )
                assert await cursor.fetchall() == [
                    {"type": "test.incremental", "payload": {"card": "•••• 1111"}}
                ]
            assert buffer.events == []
            emit("test.final", {"status": "completed"})
        async with pool.connection() as connection:
            cursor = await connection.execute(
                "SELECT type FROM run_events WHERE thread_id = %s ORDER BY id",
                (thread_id,),
            )
            assert [row["type"] for row in await cursor.fetchall()] == [
                "test.incremental",
                "test.final",
            ]
    assert current_events.get() is None
