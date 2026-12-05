"""Live browser-skill matrix: 8 evidence tasks × 2 layouts against real NIM.

Written during Claude's Phase 3 review. Run with the mock sites up:
    PYTHONPATH=. uv run python evals/browser_matrix.py
Each task is checked against scenario truth; report pass/fail, actions, and seconds.
A task failure (including an LLM error) is recorded as FAIL; the script never aborts mid-matrix.
"""

import asyncio
import json
import time

import httpx

from disputedesk.browser.actor import BrowserActor
from disputedesk.browser.session import BrowserSession
from disputedesk.config import get_settings
from disputedesk.events import buffered_events
from disputedesk.schemas import EvidenceKey as K

s = get_settings()
tok = {"X-Admin-Token": s.site_admin_token.get_secret_value()}
cases = json.load(open("data/scenarios/dev.json"))


def by(f):
    return next(c for c in cases if f(c))


c131 = by(
    lambda c: (
        c["dispute"]["reason_code"] == "13.1" and "address_change_in_messages" in c["gold"]["trap"]
    )
)
c104 = by(lambda c: c["dispute"]["reason_code"] == "10.4")
c132 = by(lambda c: c["dispute"]["reason_code"] == "13.2")
c133 = by(lambda c: c["dispute"]["reason_code"] == "13.3")
cref = by(lambda c: c["store"]["order"]["refunds"])


def cid(c):
    return c["store"]["customer"]["customer_id"]


tasks = [
    (
        "dispute",
        "payport",
        f"Open dispute {c131['dispute']['dispute_id']} and extract its details.",
        K.DISPUTE,
        lambda d: (
            d["dispute_id"] == c131["dispute"]["dispute_id"]
            and float(d["amount"]) == c131["dispute"]["amount"]
        ),
    ),
    (
        "order via dispute",
        "payport",
        f"Find the store order for dispute {c131['dispute']['dispute_id']} and extract the "
        f"order details.",
        K.ORDER_DETAILS,
        lambda d: (
            d["order_id"] == c131["dispute"]["order_reference"]
            and len(d.get("shipments") or []) == len(c131["store"]["order"]["shipments"])
        ),
    ),
    (
        "tracking",
        "parceltrack",
        f"Look up tracking number {c131['carrier']['shipments'][0]['tracking_number']} and "
        f"extract delivery tracking.",
        K.DELIVERY_TRACKING,
        lambda d: (
            d["status"] == c131["carrier"]["shipments"][0]["status"]
            and bool(d.get("delivery_address"))
        ),
    ),
    (
        "history page 2",
        "shopdash",
        f"Open customer {cid(c104)}'s order history, go to page 2, and extract the prior "
        f"transactions shown there.",
        K.PRIOR_TRANSACTIONS,
        lambda d: 2 in d.get("pages_viewed", []) and len(d["transactions"]) >= 2,
    ),
    (
        "address-change msgs",
        "shopdash",
        f"Open the messages for customer {cid(c131)} and extract any address change requests.",
        K.ADDRESS_CHANGE_REQUEST,
        lambda d: any(
            (m.get("address") or "").startswith(x["address"][:8])
            for m in d
            for x in c131["store"]["messages"]
            if x.get("address")
        ),
    ),
    (
        "subscription",
        "shopdash",
        f"Open the subscription page for customer {cid(c132)} and extract the subscription.",
        K.SUBSCRIPTION,
        lambda d: d["plan"] == c132["store"]["subscription"]["plan"],
    ),
    (
        "product listing",
        "shopdash",
        f"Open the product listing for SKU {c133['store']['order']['items'][0]['sku']} and "
        f"extract the product description.",
        K.PRODUCT_DESCRIPTION,
        lambda d: d["sku"] == c133["store"]["order"]["items"][0]["sku"],
    ),
    (
        "refunds",
        "shopdash",
        f"Open order {cref['store']['order']['order_id']} and extract its refunds.",
        K.REFUNDS,
        lambda d: len(d) >= 1 and d[0]["charge_id"] == cref["store"]["order"]["charge_id"],
    ),
]


async def one(name, site, goal, key, check, layout):
    t = time.time()
    try:
        async with BrowserSession(thread_id=f"matrix-{layout}-{name.replace(' ', '_')}") as sess:
            r = await BrowserActor(sess).run(goal, site=site, extract_key=key)
    except Exception as error:
        return False, 0, time.time() - t, f"crashed: {type(error).__name__}"
    data = r.evidence.grounding.data if r.evidence else None
    try:
        ok = bool(r.success and data is not None and check(data))
    except Exception:
        ok = False
    return (
        ok,
        r.actions,
        time.time() - t,
        (r.reason or (r.evidence.grounding.rejected if r.evidence else "")),
    )


async def main():
    rows = []
    for layout in ("a", "b"):
        for site in ("shopdash", "parceltrack", "payport"):
            httpx.post(
                getattr(s, f"{site}_url") + "/admin/reset",
                headers=tok,
                json={"scenario_file": "dev.json", "layout": layout},
            ).raise_for_status()
        for task in tasks:
            ok, n, dt, why = await one(*task, layout)
            rows.append((layout, task[0], ok, n, dt))
            print(
                f"layout {layout} | {task[0]:20s} | {'PASS' if ok else 'FAIL'} | "
                f"actions={n:2d} | {dt:5.1f}s | {why if not ok else ''}",
                flush=True,
            )
    print(
        f"TOTAL {sum(r[2] for r in rows)}/{len(rows)} passed; "
        f"mean actions {sum(r[3] for r in rows) / len(rows):.1f}; "
        f"mean time {sum(r[4] for r in rows) / len(rows):.1f}s"
    )
    ev = [e for e in buffered_events() if e.type.startswith("guardrail")]
    print(
        "guardrail events during normal tasks:",
        {t: sum(1 for e in ev if e.type == t) for t in {e.type for e in ev}},
    )


asyncio.run(main())
