"""Evidence merging and browser-failure isolation with explicit test fakes."""

from types import SimpleNamespace

from data.generate import generate
from disputedesk.agent.executor import execute_plan, known_identifiers, merge_evidence
from disputedesk.browser.extract import ExtractionResult
from disputedesk.schemas import EvidenceBundle
from disputedesk.schemas import EvidenceKey as K
from disputedesk.security.grounding import GroundingResult


def extraction(key, data):
    return ExtractionResult(
        key=key,
        source_url="http://localhost:8101/unit",
        grounding=GroundingResult(data=data, usable=True),
    )


def test_merge_histories_pages_refunds_and_both_orders():
    case = generate()["dev"][0]
    bundle = EvidenceBundle(dispute=case["dispute"])
    bundle = merge_evidence(bundle, extraction(K.ORDER_DETAILS, case["store"]["order"]))
    assert bundle.refunds == [] and bundle.sources[K.REFUNDS]
    rows = case["store"]["history"]
    for page, selected in ((1, rows[:10]), (2, rows[10:])):
        bundle = merge_evidence(
            bundle,
            extraction(
                K.PRIOR_TRANSACTIONS,
                {"transactions": selected, "pages_viewed": [page], "total_pages": 2},
            ),
        )
    assert bundle.prior_transactions.complete
    assert len(bundle.prior_transactions.transactions) == len({r["order_id"] for r in rows})
    for charge, order in [("ch-disputed", case["store"]["order"]), ("ch-duplicate", rows[0])]:
        bundle = merge_evidence(
            bundle, extraction(K.DISTINCT_ORDERS, [{"charge_id": charge, "order": order}])
        )
    assert len(bundle.distinct_orders) == 2
    ids = known_identifiers(bundle)
    assert case["dispute"]["dispute_id"] in ids["dispute_id"]
    assert case["store"]["order"]["customer_id"] in ids["customer_id"]
    assert case["store"]["order"]["items"][0]["sku"] in ids["sku"]


async def test_failed_step_leaves_evidence_missing_and_continues(monkeypatch):
    case = generate()["dev"][0]
    state = {
        "evidence": EvidenceBundle(dispute=case["dispute"]).model_dump(mode="json"),
        "plan": {
            "version": 1,
            "revision_reason": "initial",
            "steps": [
                {
                    "id": "one",
                    "site": "shopdash",
                    "evidence_key": "order_details",
                    "goal": "Read order",
                    "rationale": "Needed",
                },
                {
                    "id": "two",
                    "site": "shopdash",
                    "evidence_key": "refunds",
                    "goal": "Read refunds",
                    "rationale": "Needed",
                },
            ],
        },
    }
    calls = []

    class FakeActor:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, goal, **kwargs):
            calls.append(goal)
            raise RuntimeError("synthetic browser failure")

    monkeypatch.setattr("disputedesk.agent.executor.BrowserActor", FakeActor)
    result = await execute_plan(state, SimpleNamespace())
    assert len(calls) == 2
    assert all(not r["success"] for r in result["step_results"])
    assert result["evidence"]["order_details"] is None
    assert result["evidence"]["refunds"] is None


async def test_distinct_step_reads_both_charge_order_pages(monkeypatch):
    case = next(
        c
        for c in generate()["dev"]
        if c["dispute"]["reason_code"] == "12.6.1"
        and len({p["order_id"] for p in c["store"]["payments"]}) >= 2
    )
    bundle = EvidenceBundle(dispute=case["dispute"])
    state = {
        "evidence": bundle.model_dump(mode="json"),
        "plan": {
            "version": 1,
            "revision_reason": "Initial",
            "steps": [
                {
                    "id": "both",
                    "site": "shopdash",
                    "evidence_key": "distinct_orders",
                    "goal": "Map both charges",
                    "rationale": "Required",
                }
            ],
        },
    }
    payments = {p["charge_id"]: p for p in case["store"]["payments"]}
    visited = []
    session = SimpleNamespace(page=SimpleNamespace(url=""))

    async def fake_mapping(session, charge):
        visited.append(charge)
        session.page.url = "http://localhost:8101/payments?charge_id=" + charge
        return GroundingResult(
            data={"charge_id": charge, "order_id": payments[charge]["order_id"]}, usable=True
        )

    class FakeActor:
        def __init__(self, *args, **kwargs):
            pass

        async def run(self, goal, **kwargs):
            from disputedesk.browser.actor import ActorResult

            target = payments[visited[-1]]
            return ActorResult(
                success=True,
                actions=1,
                evidence=extraction(
                    K.DISTINCT_ORDERS,
                    [{"charge_id": target["charge_id"], "order": target["order"]}],
                ),
            )

    monkeypatch.setattr("disputedesk.agent.executor.extract_payment_reference", fake_mapping)
    monkeypatch.setattr("disputedesk.agent.executor.BrowserActor", FakeActor)
    result = await execute_plan(state, session)
    assert set(visited) == {bundle.dispute.charge_id, bundle.dispute.duplicate_charge_id}
    assert len(result["evidence"]["distinct_orders"]) == 2
    assert result["step_results"][0]["success"]


async def test_conditional_messages_stay_missing_until_address_verifier_requires_them(monkeypatch):
    case = next(c for c in generate()["dev"] if c["dispute"]["reason_code"] == "13.1")
    bundle = EvidenceBundle(dispute=case["dispute"], order_details=case["store"]["order"])
    state = {
        "evidence": bundle.model_dump(mode="json"),
        "plan": {
            "version": 1,
            "revision_reason": "Initial",
            "steps": [
                {
                    "id": "conditional",
                    "site": "shopdash",
                    "evidence_key": "address_change_request",
                    "goal": "If addresses differ, read messages",
                    "rationale": "Conditional",
                }
            ],
        },
    }

    class UnexpectedActor:
        def __init__(self, *args, **kwargs):
            raise AssertionError("Conditional source is not needed yet")

    monkeypatch.setattr("disputedesk.agent.executor.BrowserActor", UnexpectedActor)
    result = await execute_plan(state, SimpleNamespace())
    assert result["evidence"]["address_change_request"] is None
    assert "deferred" in result["step_results"][0]["reason"]
