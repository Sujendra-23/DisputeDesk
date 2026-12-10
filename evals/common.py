"""Shared evaluation plumbing: reset sites/memory, run one real case, read its trace.

Nothing here fakes a model, browser or verdict: every case runs the real graph
against the running mock sites and NIM, and verdicts come from PayPort's
/admin/adjudicate (the issuer). Admin endpoints are used only by this harness,
never by the agent (G2 blocks /admin for the agent's browser).
"""

import asyncio
import json
import time
from pathlib import Path

import httpx

from disputedesk.agent.graph import new_thread_id, run_case
from disputedesk.config import Settings
from disputedesk.db import open_pool
from disputedesk.memory.store import MemoryStore, sync_outcomes

SCENARIOS = Path("data/scenarios")
SITES = ("shopdash", "parceltrack", "payport")


def load_cases(split: str) -> list[dict]:
    return json.loads((SCENARIOS / f"{split}.json").read_text())


def _admin(settings: Settings) -> dict[str, str]:
    return {"X-Admin-Token": settings.site_admin_token.get_secret_value()}


async def reset_sites(
    settings: Settings, split: str, layout: str = "a", hold_back: tuple[str, ...] = ()
) -> None:
    """Load a scenario split into all three sites (`hold_back`: demo-only hidden disputes)."""
    async with httpx.AsyncClient(timeout=30) as client:
        for site in SITES:
            url = getattr(settings, f"{site}_url").rstrip("/") + "/admin/reset"
            response = await client.post(
                url,
                headers=_admin(settings),
                json={
                    "scenario_file": f"{split}.json",
                    "layout": layout,
                    "hold_back": list(hold_back),
                },
            )
            response.raise_for_status()


async def adjudicate(settings: Settings) -> list[dict]:
    """The issuer decides every submitted challenge (including the hidden 13.1 rule)."""
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            settings.payport_url.rstrip("/") + "/admin/adjudicate", headers=_admin(settings)
        )
        response.raise_for_status()
        return response.json()["results"]


async def reset_memory(settings: Settings, *, min_fight_amount: str | None = None) -> None:
    """Forget learned memory; optionally restore the benchmark merchant preference."""
    async with open_pool(settings) as pool:
        store = MemoryStore(pool, settings)
        await store.reset()
        if min_fight_amount is not None:
            from decimal import Decimal

            await store.set_preference("min_fight_amount", Decimal(min_fight_amount), "merchant_ui")


async def events_for(settings: Settings, thread_id: str) -> list[dict]:
    async with open_pool(settings) as pool:
        async with pool.connection() as connection:
            rows = await (
                await connection.execute(
                    "SELECT type, payload, ts FROM run_events WHERE thread_id = %s "
                    "AND type <> 'browser.snapshot' ORDER BY id",
                    (thread_id,),
                )
            ).fetchall()
    return [{"type": r["type"], "payload": r["payload"], "ts": r["ts"].isoformat()} for r in rows]


async def run_one(settings: Settings, dispute_id: str) -> dict:
    """Run one case end to end with the auto-approver; never raises (failures are results)."""
    thread_id = new_thread_id(dispute_id)
    started = time.monotonic()
    try:
        state = await run_case(
            dispute_id, auto_approve=True, settings=settings, start_thread_id=thread_id
        )
        error = None
    except Exception as exc:  # Crashes are measured, not hidden.
        state, error = {}, type(exc).__name__
    return {
        "dispute_id": dispute_id,
        "thread_id": thread_id,
        "seconds": round(time.monotonic() - started, 1),
        "status": state.get("status", "crashed"),
        "error": error,
        "decision": (state.get("decision") or {}).get("decision"),
        "explanation": (state.get("decision") or {}).get("explanation"),
        "confidence": (state.get("decision") or {}).get("confidence"),
        "flags": (state.get("decision") or {}).get("flags", []),
        "strategy": (state.get("rule_result") or {}).get("strategy"),
        "plans": len(state.get("plans", [])),
        "replans": state.get("replans", 0),
        # Only grounded values are ever merged into the bundle (G8), so presence = grounded.
        "evidence_keys": sorted(
            key
            for key, value in (state.get("evidence") or {}).items()
            if key not in {"dispute", "sources"} and value not in (None, [], {})
        ),
        "confirmation": state.get("confirmation"),
        "letter": (state.get("packet") or {}).get("letter"),
        "packet_evidence": [
            {"category": e["category"], "facts": e["facts"]}
            for e in (state.get("packet") or {}).get("evidence", [])
        ],
        "budget": state.get("budget", {}),
    }


async def record_verdicts(settings: Settings) -> list[dict]:
    verdicts = await adjudicate(settings)
    if settings.memory == "on":
        await sync_outcomes(settings)
    return verdicts


def run(coro):
    return asyncio.run(coro)
