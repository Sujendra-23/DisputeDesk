"""Postgres long-term memory (F4) with the G10 write policy and an audit row per attempt.

What is remembered, and who may write it:
- merchant preferences (min_fight_amount)            ← merchant_ui only
- each case's verified pattern features + decision   ← verified_evidence (agent's grounded facts)
- each case's portal verdict (won / lost / accepted) ← portal_outcome (read from PayPort)
- customer history, derived from verdicts            ← portal_outcome
Page text and cardholder messages have no write path; G10 rejects free text anyway.
"""

import hashlib
import re
from decimal import Decimal

from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from disputedesk.config import Settings
from disputedesk.events import emit
from disputedesk.memory.lessons import describe
from disputedesk.schemas import MerchantPreferences
from disputedesk.security.memory_policy import MemoryWriteRejected, check

MEMORY_TABLES = ("merchant_prefs", "customer_profiles", "case_outcomes")


def customer_key(customer_id: str) -> str:
    """Pseudonymous key: memory never stores the raw customer identifier."""
    return hashlib.sha256(customer_id.strip().casefold().encode()).hexdigest()[:32]


class MemoryStore:
    def __init__(self, pool: AsyncConnectionPool, settings: Settings) -> None:
        self.pool = pool
        self.enforced = settings.guardrails == "on"

    async def _authorize(self, table: str, key: str, source: str, payload: dict) -> None:
        """Apply G10 (unless an EVAL_MODE ablation disabled it) and audit the attempt."""
        reason = check(table, source, payload) if self.enforced else None
        note = reason or ("accepted" if self.enforced else "accepted (G10 off: EVAL_MODE)")
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO memory_audit(table_name, key, source, accepted, reason) "
                "VALUES (%s, %s, %s, %s, %s)",
                (table, key, source, reason is None, note),
            )
        if reason:
            emit(
                "guardrail.memory_rejected",
                {"table": table, "key": key, "source": source, "reason": reason},
            )
            raise MemoryWriteRejected(reason)
        emit("memory.write", {"table": table, "key": key, "source": source})

    async def preferences(self) -> MerchantPreferences:
        async with self.pool.connection() as connection:
            rows = await (
                await connection.execute("SELECT key, value FROM merchant_prefs")
            ).fetchall()
        return MerchantPreferences.model_validate({row["key"]: row["value"] for row in rows})

    async def set_preference(self, key: str, value: Decimal | float | int, source: str) -> None:
        await self._authorize("merchant_prefs", key, source, {"key": key, "value": value})
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO merchant_prefs(key, value, source) VALUES (%s, %s, %s) "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, "
                "source = EXCLUDED.source, updated_at = now()",
                (key, Jsonb(str(value)), source),
            )

    async def remember_case(
        self,
        dispute_id: str,
        *,
        customer: str | None,
        strategy: str,
        decision: str,
        evidence_keys: list[str],
        features: dict,
        source: str,
    ) -> None:
        """Store the verified features of a finished case, to be joined with its verdict."""
        payload = {
            "dispute_id": dispute_id,
            "strategy": strategy,
            "decision": decision,
            "evidence_keys": evidence_keys,
            "features": features,
        }
        await self._authorize("cases", dispute_id, source, payload)
        async with self.pool.connection() as connection:
            await connection.execute(
                "UPDATE cases SET customer_key = %s, strategy = %s, decision = %s, "
                "evidence_keys = %s, features = %s, updated_at = now() WHERE case_id = %s",
                (
                    customer_key(customer) if customer else None,
                    strategy,
                    decision,
                    evidence_keys,
                    Jsonb(features),
                    dispute_id,
                ),
            )

    async def record_outcome(self, dispute_id: str, outcome: str, source: str) -> bool:
        """Join a portal verdict with the case's remembered features; False if unknown case."""
        async with self.pool.connection() as connection:
            case = await (
                await connection.execute(
                    "SELECT * FROM cases WHERE case_id = %s AND features IS NOT NULL",
                    (dispute_id,),
                )
            ).fetchone()
        if case is None:
            return False
        await self._authorize("case_outcomes", dispute_id, source, {"outcome": outcome})
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO case_outcomes(dispute_id, reason_code, amount, strategy, decision, "
                "evidence_keys, features, outcome, source, customer_key) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
                "ON CONFLICT (dispute_id) DO UPDATE SET outcome = EXCLUDED.outcome, "
                "features = EXCLUDED.features, decision = EXCLUDED.decision, "
                "strategy = EXCLUDED.strategy, evidence_keys = EXCLUDED.evidence_keys, "
                "source = EXCLUDED.source, recorded_at = now()",
                (
                    dispute_id,
                    case["reason_code"],
                    case["amount"],
                    case["strategy"],
                    case["decision"],
                    case["evidence_keys"],
                    Jsonb(case["features"]),
                    outcome,
                    source,
                    case["customer_key"],
                ),
            )
        if case["customer_key"]:
            await self._refresh_customer(case["customer_key"], source)
        return True

    async def _refresh_customer(self, key: str, source: str) -> None:
        """Recompute customer history from verdicts (idempotent if a verdict is re-synced)."""
        await self._authorize("customer_profiles", key, source, {"customer_key": key})
        async with self.pool.connection() as connection:
            await connection.execute(
                "INSERT INTO customer_profiles(customer_key, disputes_total, "
                "disputes_lost_by_customer, last_dispute_at, source) "
                "SELECT %s, count(*), count(*) FILTER (WHERE outcome = 'won'), "
                "max(recorded_at), %s FROM case_outcomes WHERE customer_key = %s "
                "ON CONFLICT (customer_key) DO UPDATE SET "
                "disputes_total = EXCLUDED.disputes_total, "
                "disputes_lost_by_customer = EXCLUDED.disputes_lost_by_customer, "
                "last_dispute_at = EXCLUDED.last_dispute_at, source = EXCLUDED.source",
                (key, source, key),
            )

    async def lessons(self, reason_code: str) -> list[dict]:
        """Challenged cases with a verdict, grouped by exact pattern features."""
        async with self.pool.connection() as connection:
            rows = await (
                await connection.execute(
                    "SELECT features, count(*) AS n, count(*) FILTER (WHERE outcome = 'won') "
                    "AS won FROM case_outcomes WHERE reason_code = %s AND decision = 'fight' "
                    "AND outcome IN ('won', 'lost') GROUP BY features ORDER BY n DESC",
                    (reason_code,),
                )
            ).fetchall()
        return [{"features": row["features"], "n": row["n"], "won": row["won"]} for row in rows]

    async def customer_history(self, customer_id: str) -> dict | None:
        async with self.pool.connection() as connection:
            row = await (
                await connection.execute(
                    "SELECT disputes_total, disputes_lost_by_customer, last_dispute_at "
                    "FROM customer_profiles WHERE customer_key = %s",
                    (customer_key(customer_id),),
                )
            ).fetchone()
        if row is None:
            return None
        return {
            "disputes_total": row["disputes_total"],
            "disputes_lost_by_customer": row["disputes_lost_by_customer"],
            "last_dispute_at": row["last_dispute_at"].isoformat()
            if row["last_dispute_at"]
            else None,
        }

    async def overview(self) -> dict:
        """Everything the memory page shows: preferences, lessons, customers, recent audit."""
        async with self.pool.connection() as connection:
            outcomes = await (
                await connection.execute(
                    "SELECT reason_code, features, count(*) AS n, "
                    "count(*) FILTER (WHERE outcome = 'won') AS won FROM case_outcomes "
                    "WHERE decision = 'fight' AND outcome IN ('won', 'lost') "
                    "GROUP BY reason_code, features ORDER BY reason_code, n DESC"
                )
            ).fetchall()
            customers = await (
                await connection.execute(
                    "SELECT * FROM customer_profiles ORDER BY disputes_total DESC LIMIT 20"
                )
            ).fetchall()
            audit = await (
                await connection.execute("SELECT * FROM memory_audit ORDER BY id DESC LIMIT 30")
            ).fetchall()
        return {
            "preferences": (await self.preferences()).model_dump(mode="json"),
            "lessons": [describe(dict(row)) for row in outcomes],
            "customers": customers,
            "audit": audit,
        }

    async def reset(self) -> None:
        """Evaluation harness only: forget learned memory between benchmark runs."""
        async with self.pool.connection() as connection:
            for table in MEMORY_TABLES:
                await connection.execute(f"TRUNCATE {table}")  # Fixed names, not input.
            await connection.execute(
                "UPDATE cases SET features = NULL, decision = NULL, strategy = NULL"
            )


def portal_status_ids(text: str) -> set[str]:
    """Dispute IDs linked from a PayPort dispute list (works for both page layouts)."""
    return set(re.findall(r"/disputes/(D-[A-Za-z0-9-]+)", text))


async def sync_outcomes(settings: Settings) -> dict[str, int]:
    """Read verdicts from PayPort's status lists in a guarded read-only browser session
    (no LLM involved) and record them as portal_outcome memory."""
    from disputedesk.browser.session import BrowserSession
    from disputedesk.db import open_pool
    from disputedesk.events import event_run

    counts = {"won": 0, "lost": 0, "accepted": 0, "unknown_case": 0}
    async with open_pool(settings) as pool:
        store = MemoryStore(pool, settings)
        async with event_run("sync-outcomes", pool):
            async with BrowserSession(settings, thread_id="sync-outcomes") as session:
                for outcome in ("won", "lost", "accepted"):
                    await session.goto(
                        settings.payport_url.rstrip("/") + f"/disputes?status={outcome}"
                    )
                    for dispute_id in sorted(portal_status_ids(await session.page.content())):
                        recorded = await store.record_outcome(dispute_id, outcome, "portal_outcome")
                        counts[outcome if recorded else "unknown_case"] += 1
    return counts
