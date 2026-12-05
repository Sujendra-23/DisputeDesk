"""PII-safe event buffering and append-only Postgres persistence for active runs."""

from asyncio import Lock as AsyncLock
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from disputedesk.security.pii import mask, mask_data


@dataclass
class Event:
    """A sanitized event without raw prompts, credentials, or model responses."""

    type: str
    payload: dict[str, Any]
    thread_id: str | None = None
    ts: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class EventBuffer:
    """A run-local buffer also safe for calls made through asyncio.to_thread."""

    thread_id: str | None = None
    events: list[Event] = field(default_factory=list)
    listener: Callable[[Event], None] | None = field(default=None, repr=False)
    _lock: Lock = field(default_factory=Lock, repr=False)
    _flush_lock: AsyncLock = field(default_factory=AsyncLock, repr=False)

    def append(self, event: Event) -> None:
        with self._lock:
            self.events.append(event)
        if self.listener is not None:
            self.listener(event)

    async def flush(self, pool: AsyncConnectionPool) -> None:
        """Persist once in insertion order, retaining events if the transaction fails."""
        if self.thread_id is None:
            return
        async with self._flush_lock:
            with self._lock:
                pending = self.events[:]
            if not pending:
                return
            async with pool.connection() as connection:
                async with connection.transaction():
                    async with connection.cursor() as cursor:
                        await cursor.executemany(
                            "INSERT INTO run_events(thread_id, ts, type, payload) "
                            "VALUES (%s,%s,%s,%s)",
                            [(e.thread_id, e.ts, e.type, Jsonb(e.payload)) for e in pending],
                        )
            with self._lock:
                del self.events[: len(pending)]


current_events: ContextVar[EventBuffer | None] = ContextVar("run_events", default=None)
_current_pool: ContextVar[AsyncConnectionPool | None] = ContextVar("event_pool", default=None)
_unscoped = EventBuffer()


def emit(event_type: str, payload: dict[str, Any]) -> Event:
    """Sanitize at the boundary so neither buffers nor Postgres receive raw PII."""
    buffer = current_events.get() or _unscoped
    event = Event(mask(event_type), mask_data(payload), buffer.thread_id)
    buffer.append(event)
    return event


def buffered_events() -> list[Event]:
    """Return events for the current scope, or standalone smoke-test events."""
    buffer = current_events.get() or _unscoped
    with buffer._lock:
        return buffer.events[:]


async def flush_current() -> None:
    """Publish buffered events after each graph node, before the run ends.

    Call from the async run context after awaiting any worker-thread LLM call.
    Standalone calls without an active event_run remain buffered in memory.
    """
    buffer, pool = current_events.get(), _current_pool.get()
    if buffer is not None and pool is not None:
        await buffer.flush(pool)


@asynccontextmanager
async def event_run(thread_id: str, pool: AsyncConnectionPool) -> AsyncIterator[EventBuffer]:
    """Bind a run for incremental flush_current calls and persist leftovers on exit."""
    buffer = EventBuffer(thread_id=thread_id)
    token = current_events.set(buffer)
    pool_token = _current_pool.set(pool)
    try:
        yield buffer
    finally:
        try:
            await buffer.flush(pool)
        finally:
            _current_pool.reset(pool_token)
            current_events.reset(token)
