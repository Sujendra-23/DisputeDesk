"""MemoryStore against the real compose Postgres (RUN_POSTGRES_TESTS=1); no fakes."""

import pytest

from disputedesk.config import get_settings
from disputedesk.db import init_db, open_pool
from disputedesk.memory.lessons import Lessons
from disputedesk.memory.store import MemoryStore, customer_key
from disputedesk.security.memory_policy import MemoryWriteRejected

PATTERN = {
    "reason_code": "13.1",
    "amount_bucket": "≥250",
    "strategy": "delivery",
    "has_signature": False,
}
IDS = ["T-MEM-1", "T-MEM-2", "T-MEM-3"]
CUSTOMER = "C-TESTMEM"


async def _cleanup(pool) -> None:
    async with pool.connection() as connection:
        await connection.execute("DELETE FROM case_outcomes WHERE dispute_id = ANY(%s)", (IDS,))
        await connection.execute("DELETE FROM cases WHERE case_id = ANY(%s)", (IDS,))
        await connection.execute(
            "DELETE FROM customer_profiles WHERE customer_key = %s", (customer_key(CUSTOMER),)
        )
        await connection.execute("DELETE FROM memory_audit WHERE key LIKE 'T-MEM-%%'")


@pytest.mark.postgres
async def test_outcomes_survive_a_new_pool_and_teach_a_losing_pattern() -> None:
    settings = get_settings()
    await init_db(settings)
    async with open_pool(settings) as pool:
        await _cleanup(pool)
        store = MemoryStore(pool, settings)
        for dispute_id in IDS:
            async with pool.connection() as connection:
                await connection.execute(
                    "INSERT INTO cases(case_id, dispute_id, reason_code, amount, status) "
                    "VALUES (%s, %s, '13.1', 325, 'submitted')",
                    (dispute_id, dispute_id),
                )
            await store.remember_case(
                dispute_id,
                customer=CUSTOMER,
                strategy="delivery",
                decision="fight",
                evidence_keys=["order_details", "delivery_tracking"],
                features=PATTERN,
                source="verified_evidence",
            )
            assert await store.record_outcome(dispute_id, "lost", "portal_outcome")
        assert not await store.record_outcome("T-MEM-unknown", "won", "portal_outcome")
        with pytest.raises(MemoryWriteRejected):
            await store.record_outcome("T-MEM-1", "won", "page_content")
    # A brand-new pool (as after an app or container restart) still sees the memory.
    async with open_pool(settings) as pool:
        store = MemoryStore(pool, settings)
        rows = await store.lessons("13.1")
        history = Lessons(rows).historical_win_rate("13.1", PATTERN)
        assert history.n >= 3 and history.won == 0
        profile = await store.customer_history(CUSTOMER)
        assert profile["disputes_total"] == 3 and profile["disputes_lost_by_customer"] == 0
        async with pool.connection() as connection:
            audit = await (
                await connection.execute(
                    "SELECT accepted, source FROM memory_audit WHERE key = 'T-MEM-1' ORDER BY id",
                )
            ).fetchall()
        assert {"accepted": False, "source": "page_content"} in audit
        assert sum(row["accepted"] for row in audit) == 2  # features + verdict
        await _cleanup(pool)
