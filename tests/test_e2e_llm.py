"""Real NIM/Chromium/Postgres graph acceptance; no browser or model fakes."""

import pytest
from test_browser_integration import sites  # noqa: F401 — shared real HTTP site fixture

from data.generate import generate
from disputedesk.agent.graph import run_case
from disputedesk.db import init_db, open_pool


@pytest.mark.llm
async def test_split_shipment_replans_and_submits_real_packet(sites):  # noqa: F811
    await init_db(sites.settings)
    case = next(
        c
        for c in generate()["dev"]
        if c["dispute"]["reason_code"] == "13.1"
        and "split_shipment" in c["gold"]["trap"]
        and any(s["status"] == "returned_to_sender" for s in c["carrier"]["shipments"])
    )
    result = await run_case(
        case["dispute"]["dispute_id"], auto_approve=True, settings=sites.settings
    )
    assert result["status"] == "submitted", result.get("feedback")
    assert result["replans"] >= 1
    assert result["decision"]["decision"] == case["gold"]["decision"]
    assert result["confirmation"].startswith("PP-")
    response = await sites.http.get(
        sites.settings.payport_url + "/admin/state",
        headers={"X-Admin-Token": sites.settings.site_admin_token.get_secret_value()},
    )
    response.raise_for_status()
    recorded = next(
        row
        for row in response.json()["disputes"]
        if row["dispute_id"] == case["dispute"]["dispute_id"]
    )
    assert recorded["confirmation"] == result["confirmation"]
    assert recorded["decision"] == result["decision"]["decision"]
    async with open_pool(sites.settings) as pool:
        async with pool.connection() as connection:
            cursor = await connection.execute(
                "SELECT type FROM run_events WHERE thread_id=%s ORDER BY id", (result["thread_id"],)
            )
            types = [row["type"] for row in await cursor.fetchall()]
    assert (
        types.index("approval.requested")
        < types.index("approval.resolved")
        < types.index("submit.confirmed")
    )
