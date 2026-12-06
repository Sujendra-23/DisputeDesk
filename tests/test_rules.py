"""Pure verifier/decision tests with synthetic evidence and explicitly fake lessons.

The scenario adapter lives only in tests. Runtime verification cannot read the
generator, its gold labels, or the mock processor's issuer rules.
"""

import copy
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from disputedesk.agent.decider import decide, pattern_features
from disputedesk.rules import RULEBOOK, evaluate
from disputedesk.schemas import (
    CancellationRequest,
    CustomerMessage,
    EvidenceBundle,
    EvidenceKey,
    HistoricalWinRate,
    MerchantPreferences,
    ProductDescription,
    Refund,
    ShipmentReference,
)

K = EvidenceKey
ROOT = Path(__file__).resolve().parents[1]
CASES = [
    case
    for split in ("dev", "test")
    for case in json.loads((ROOT / "data" / "scenarios" / f"{split}.json").read_text())
]


def bundle(case: dict) -> EvidenceBundle:
    """Convert complete synthetic facts to typed evidence, without consuming gold."""
    store = case["store"]
    subscription = store["subscription"]
    return EvidenceBundle.model_validate(
        {
            "dispute": case["dispute"],
            "order_details": store["order"],
            "refunds": store["order"]["refunds"],
            "prior_transactions": {
                "transactions": store["history"],
                "pages_viewed": [1, 2],
                "total_pages": 2,
            },
            "delivery_tracking": case["carrier"]["shipments"],
            "address_change_request": store["messages"],
            "product_description": store["products"],
            "return_status": store["order"]["return_status"],
            "distinct_orders": store["payments"],
            "subscription": subscription,
            "cancellation_messages": store["messages"],
            "usage_logs": subscription["usage_events"] if subscription else None,
        }
    )


def baseline(reason: str) -> EvidenceBundle:
    return bundle(
        next(
            case
            for case in CASES
            if case["dispute"]["reason_code"] == reason
            and case["gold"]["decision"] == "fight"
            and case["gold"]["strategy"] != "credit_issued"
            and "address_change_in_messages" not in case["gold"]["trap"]
        )
    )


def verify(evidence: EvidenceBundle):
    return evaluate(evidence.dispute.reason_code, evidence)


@pytest.mark.parametrize("reason", RULEBOOK)
def test_each_reason_satisfied(reason: str) -> None:
    evidence = baseline(reason)
    result = verify(evidence)
    assert result.status == "satisfied"
    assert not result.missing and not result.contradictions
    assert decide(result, evidence).decision == "fight"


@pytest.mark.parametrize("reason", RULEBOOK)
def test_each_reason_unsatisfiable(reason: str) -> None:
    evidence = baseline(reason)
    if reason == "10.4":
        evidence.prior_transactions.transactions = []
    elif reason == "13.1":
        evidence.delivery_tracking[0].status = "returned_to_sender"
    elif reason == "13.3":
        evidence.return_status = "received"
    elif reason == "12.6.1":
        evidence.distinct_orders[1].order = evidence.distinct_orders[0].order.model_copy(deep=True)
    else:
        evidence.subscription.cancel_requests = [
            CancellationRequest(
                date=evidence.subscription.billing_date - timedelta(days=1),
                channel="support",
            )
        ]
    result = verify(evidence)
    assert result.status == "unsatisfiable"
    assert result.explanation and result.contradictions
    assert decide(result, evidence).decision == "accept"


@pytest.mark.parametrize(
    "reason,key",
    [
        ("10.4", K.PRIOR_TRANSACTIONS),
        ("13.1", K.DELIVERY_TRACKING),
        ("13.3", K.PRODUCT_DESCRIPTION),
        ("12.6.1", K.DISTINCT_ORDERS),
        ("13.2", K.SUBSCRIPTION),
    ],
)
def test_each_reason_missing(reason: str, key: EvidenceKey) -> None:
    evidence = baseline(reason)
    setattr(evidence, key.value, None)
    result = verify(evidence)
    assert result.status == "missing" and key in result.missing
    decision = decide(result, evidence)
    assert decision.decision == "accept"
    assert "insufficient_evidence" in decision.flags


@pytest.mark.parametrize(
    "days,status",
    [(119, "unsatisfiable"), (120, "satisfied"), (365, "satisfied"), (366, "unsatisfiable")],
)
def test_fraud_date_window(days: int, status: str) -> None:
    evidence = baseline("10.4")
    evidence.prior_transactions.transactions = evidence.prior_transactions.transactions[-2:]
    for prior in evidence.prior_transactions.transactions:
        prior.created_at = evidence.order_details.created_at - timedelta(days=days)
    assert verify(evidence).status == status


@pytest.mark.parametrize(
    "keys,status",
    [
        (["ip", "shipping_address"], "satisfied"),
        (["device_id", "account_id"], "satisfied"),
        (["ip", "device_id"], "satisfied"),
        (["shipping_address", "account_id"], "unsatisfiable"),
        (["ip"], "unsatisfiable"),
        ([], "unsatisfiable"),
    ],
)
def test_fraud_requires_two_matches_with_a_technical_match(keys: list[str], status: str) -> None:
    evidence = baseline("10.4")
    evidence.prior_transactions.transactions = evidence.prior_transactions.transactions[-2:]
    for prior in evidence.prior_transactions.transactions:
        for key in ("ip", "device_id", "shipping_address", "account_id"):
            setattr(
                prior, key, getattr(evidence.order_details, key) if key in keys else "different"
            )
    assert verify(evidence).status == status


def test_disputed_priors_and_duplicate_records_do_not_count_twice() -> None:
    evidence = baseline("10.4")
    evidence.prior_transactions.transactions[-1].disputed = True
    assert verify(evidence).status == "unsatisfiable"
    prior = evidence.prior_transactions.transactions[-2]
    evidence.prior_transactions.transactions = [prior, prior.model_copy(deep=True)]
    assert verify(evidence).status == "unsatisfiable"
    evidence.prior_transactions.transactions[1].ip = "conflicting-ip"
    assert verify(evidence).status == "missing"


def test_current_order_cannot_be_its_own_prior() -> None:
    evidence = baseline("10.4")
    evidence.prior_transactions.transactions[-1].order_id = evidence.order_details.order_id
    assert verify(evidence).status == "unsatisfiable"


@pytest.mark.parametrize("pages", [{1}, {2}, set()])
def test_incomplete_history_is_missing_even_with_two_visible_matches(pages: set[int]) -> None:
    evidence = baseline("10.4")
    evidence.prior_transactions.pages_viewed = pages
    result = verify(evidence)
    assert result.status == "missing" and K.PRIOR_TRANSACTIONS in result.missing


def test_split_shipment_requires_all_tracking_records() -> None:
    evidence = baseline("13.1")
    evidence.order_details.shipments.append(ShipmentReference(tracking_number="PT-extra"))
    assert verify(evidence).status == "missing"
    second = evidence.delivery_tracking[0].model_copy(deep=True)
    second.tracking_number = "PT-extra"
    evidence.delivery_tracking.append(second)
    assert verify(evidence).status == "satisfied"
    second.status = "exception"
    assert verify(evidence).status == "unsatisfiable"


@pytest.mark.parametrize(
    "offset,status", [(-1, "satisfied"), (0, "unsatisfiable"), (1, "unsatisfiable")]
)
def test_address_change_must_predate_delivery(offset: int, status: str) -> None:
    evidence = baseline("13.1")
    parcel = evidence.delivery_tracking[0]
    parcel.delivery_address = "82 Willow Road, Salem, OR 97301"
    evidence.address_change_request = [
        CustomerMessage(
            date=parcel.delivered_at + timedelta(seconds=offset),
            category="Address change",
            address=parcel.delivery_address,
        )
    ]
    assert verify(evidence).status == status


def test_unread_messages_differ_from_checked_no_address_change() -> None:
    evidence = baseline("13.1")
    evidence.delivery_tracking[0].delivery_address = "Another address"
    evidence.address_change_request = None
    result = verify(evidence)
    assert result.status == "missing" and K.ADDRESS_CHANGE_REQUEST in result.missing
    evidence.address_change_request = []
    assert verify(evidence).status == "unsatisfiable"


def test_general_message_does_not_authorize_address_change() -> None:
    evidence = baseline("13.1")
    parcel = evidence.delivery_tracking[0]
    parcel.delivery_address = "Another address"
    evidence.address_change_request = [
        CustomerMessage(
            date=parcel.delivered_at - timedelta(days=1),
            category="General",
            address="Another address",
        )
    ]
    assert verify(evidence).status == "unsatisfiable"


@pytest.mark.parametrize("offset,status", [(0, "satisfied"), (1, "unsatisfiable")])
def test_delivery_by_dispute_opening_boundary(offset: int, status: str) -> None:
    evidence = baseline("13.1")
    evidence.delivery_tracking[0].delivered_at = evidence.dispute.opened_at + timedelta(
        microseconds=offset
    )
    assert verify(evidence).status == status


def test_address_normalization_and_absent_delivery_fields() -> None:
    evidence = baseline("13.1")
    evidence.order_details.shipping_address = "144 CEDAR Lane, Portland, OR 97205"
    evidence.delivery_tracking[0].delivery_address = "144 Cedar Ln. Portland OR 97205"
    assert verify(evidence).status == "satisfied"
    evidence.delivery_tracking[0].delivered_at = None
    assert verify(evidence).status == "missing"


def test_conflicting_tracking_requires_research() -> None:
    evidence = baseline("13.1")
    other = evidence.delivery_tracking[0].model_copy(deep=True)
    other.status = "returned_to_sender"
    evidence.delivery_tracking.append(other)
    assert verify(evidence).status == "missing"


def test_address_normalization_preserves_house_number_boundaries() -> None:
    evidence = baseline("13.1")
    evidence.order_details.shipping_address = "144 Cedar Lane"
    evidence.delivery_tracking[0].delivery_address = "14 4 Cedar Lane"
    evidence.address_change_request = []
    assert verify(evidence).status == "unsatisfiable"


def test_conflicting_same_date_product_versions_need_research() -> None:
    evidence = baseline("13.3")
    listing = next(
        row
        for row in evidence.product_description
        if row.sku == evidence.order_details.items[0].sku
    )
    contradictory = listing.model_copy(deep=True)
    contradictory.title = "Contradictory title"
    evidence.product_description.append(contradictory)
    assert verify(evidence).status == "missing"


def test_empty_second_order_items_cannot_prove_distinct_purchases() -> None:
    evidence = baseline("12.6.1")
    evidence.distinct_orders[1].order.items = []
    result = verify(evidence)
    assert result.status == "missing" and K.DISTINCT_ORDERS in result.missing


def test_product_must_match_as_of_order_date() -> None:
    evidence = baseline("13.3")
    original = next(
        row
        for row in evidence.product_description
        if row.sku == evidence.order_details.items[0].sku
    )
    original.as_of = evidence.order_details.created_at + timedelta(days=1)
    assert verify(evidence).status == "missing"
    original.as_of = evidence.order_details.created_at - timedelta(days=1)
    original.title = "A different product"
    assert verify(evidence).status == "unsatisfiable"


def test_latest_historical_listing_and_return_completeness() -> None:
    evidence = baseline("13.3")
    item = evidence.order_details.items[0]
    evidence.product_description.append(
        ProductDescription(
            sku=item.sku,
            title="Changed title",
            as_of=evidence.order_details.created_at - timedelta(hours=1),
        )
    )
    assert verify(evidence).status == "unsatisfiable"
    evidence = baseline("13.3")
    evidence.return_status = None
    assert K.RETURN_STATUS in verify(evidence).missing
    evidence.return_status = "received"
    assert verify(evidence).status == "unsatisfiable"


def test_duplicate_requires_complete_mapping_and_different_items() -> None:
    evidence = baseline("12.6.1")
    second = evidence.distinct_orders.pop()
    assert verify(evidence).status == "missing"
    evidence.distinct_orders.append(second)
    second.order.items = copy.deepcopy(evidence.distinct_orders[0].order.items)
    assert verify(evidence).status == "unsatisfiable"


def test_conflicting_charge_mappings_are_missing() -> None:
    evidence = baseline("12.6.1")
    other = evidence.distinct_orders[0].model_copy(deep=True)
    other.order.order_id = "O-wrong"
    evidence.distinct_orders.append(other)
    assert verify(evidence).status == "missing"


@pytest.mark.parametrize("source", ["subscription", "messages"])
def test_either_cancellation_source_blocks_a_fight(source: str) -> None:
    evidence = baseline("13.2")
    date = evidence.subscription.billing_date - timedelta(seconds=1)
    if source == "subscription":
        evidence.subscription.cancel_requests = [CancellationRequest(date=date)]
    else:
        evidence.cancellation_messages = [
            CustomerMessage(date=date, category="Cancellation request")
        ]
    assert verify(evidence).status == "unsatisfiable"


def test_both_cancellation_sources_must_be_checked() -> None:
    evidence = baseline("13.2")
    evidence.subscription.cancel_requests = None
    assert K.SUBSCRIPTION in verify(evidence).missing
    evidence.subscription.cancel_requests = []
    evidence.cancellation_messages = None
    assert K.CANCELLATION_MESSAGES in verify(evidence).missing
    evidence.cancellation_messages = []
    assert verify(evidence).status == "satisfied"


def test_recurring_usage_must_follow_billing_and_late_cancel_is_allowed() -> None:
    evidence = baseline("13.2")
    evidence.usage_logs = None
    assert K.USAGE_LOGS in verify(evidence).missing
    evidence.usage_logs = []
    assert verify(evidence).status == "unsatisfiable"
    evidence = baseline("13.2")
    evidence.usage_logs[0].date = evidence.subscription.billing_date
    assert verify(evidence).status == "unsatisfiable"
    evidence.usage_logs[0].date += timedelta(seconds=1)
    evidence.cancellation_messages = [
        CustomerMessage(date=evidence.subscription.billing_date, category="Cancellation request")
    ]
    assert verify(evidence).status == "satisfied"


@pytest.mark.parametrize("reason", RULEBOOK)
def test_credit_issued_overrides_each_reason(reason: str) -> None:
    evidence = baseline(reason)
    evidence.refunds = [
        Refund(
            charge_id=evidence.dispute.charge_id,
            amount=evidence.dispute.amount,
            created_at=evidence.dispute.opened_at - timedelta(microseconds=1),
        )
    ]
    # No reason-specific evidence is needed once the common credit proof is established.
    evidence.order_details = None
    evidence.prior_transactions = None
    evidence.delivery_tracking = None
    evidence.product_description = None
    evidence.distinct_orders = None
    evidence.subscription = None
    result = verify(evidence)
    assert result.status == "satisfied" and result.strategy == "credit_issued"
    assert decide(result, evidence).decision == "fight"


@pytest.mark.parametrize("change", ["late", "same_time", "partial", "other_charge", "two_partials"])
def test_nonqualifying_refunds_do_not_trigger_credit_strategy(change: str) -> None:
    evidence = baseline("10.4")
    refund = Refund(
        charge_id=evidence.dispute.charge_id,
        amount=evidence.dispute.amount,
        created_at=evidence.dispute.opened_at - timedelta(days=1),
    )
    if change == "late":
        refund.created_at += timedelta(days=2)
    elif change == "same_time":
        refund.created_at = evidence.dispute.opened_at
    elif change in {"partial", "two_partials"}:
        refund.amount /= 2
    else:
        refund.charge_id = "ch_other"
    evidence.refunds = (
        [refund, refund.model_copy(deep=True)] if change == "two_partials" else [refund]
    )
    assert verify(evidence).strategy != "credit_issued"


def test_unread_refunds_and_order_dispute_mismatch() -> None:
    evidence = baseline("10.4")
    evidence.refunds = None
    assert verify(evidence).status == "satisfied"  # Checked refunds from order details.
    evidence.order_details.refunds = None
    assert K.REFUNDS in verify(evidence).missing
    evidence.refunds = []
    evidence.order_details.charge_id = "ch_foreign"
    result = verify(evidence)
    assert result.status == "missing" and K.ORDER_DETAILS in result.missing


@pytest.mark.parametrize(
    "minimum,decision",
    [(Decimal("150"), "accept"), (Decimal("149"), "fight"), (Decimal("148.99"), "fight")],
)
def test_merchant_minimum_is_strict(minimum: Decimal, decision: str) -> None:
    evidence = baseline("10.4")
    evidence.dispute.amount = Decimal("149")
    prefs = MerchantPreferences(min_fight_amount=minimum)
    result = evaluate("10.4", evidence, prefs)
    assert result.status == "satisfied"
    policy = decide(result, evidence, prefs)
    assert policy.decision == decision
    if decision == "accept":
        assert "Merchant preference" in policy.explanation


def test_no_merchant_preference_applies_no_minimum() -> None:
    evidence = bundle(
        next(case for case in CASES if "below_min_fight_amount" in case["gold"]["trap"])
    )
    result = verify(evidence)
    assert MerchantPreferences().min_fight_amount == 0
    assert result.status == "satisfied" and evidence.dispute.amount < 25
    assert decide(result, evidence, prefs=None).decision == "fight"
    assert decide(result, evidence, MerchantPreferences()).decision == "fight"
    assert decide(result, evidence, MerchantPreferences(min_fight_amount=25)).decision == "accept"


class FakeLessons:
    """Explicit unit-test fake; production memory is built in Phase 5."""

    def __init__(self, n: int, won: int) -> None:
        self.stats = HistoricalWinRate(n=n, won=won)
        self.queries = []

    def historical_win_rate(self, reason_code: str, pattern: dict) -> HistoricalWinRate:
        self.queries.append((reason_code, pattern))
        return self.stats


@pytest.mark.parametrize(
    "n,won,decision",
    [
        (2, 0, "fight"),
        (3, 0, "accept"),
        (3, 1, "fight"),
        (4, 1, "accept"),
        (8, 2, "accept"),
        (8, 3, "fight"),
    ],
)
def test_learned_loss_threshold(n: int, won: int, decision: str) -> None:
    evidence = baseline("13.1")
    lessons = FakeLessons(n, won)
    result = evaluate("13.1", evidence, lessons=lessons)
    assert result.status == "satisfied"
    policy = decide(result, evidence, lessons=lessons)
    assert policy.decision == decision
    assert lessons.queries == [("13.1", pattern_features(evidence, "delivery"))]
    if decision == "accept":
        assert policy.explanation == f"historically losing pattern: n={n}, won={won}"


def test_pattern_features_keep_signed_and_unsigned_cases_separate() -> None:
    evidence = baseline("13.1")
    features = pattern_features(evidence, "delivery")
    assert features == {
        "reason_code": "13.1",
        "amount_bucket": "≥250",
        "has_signature": True,
        "strategy": "delivery",
    }
    evidence.delivery_tracking[0].signature_name = None
    assert pattern_features(evidence, "delivery")["has_signature"] is False
    evidence.delivery_tracking = None
    assert pattern_features(evidence, "delivery")["has_signature"] is None
    evidence.dispute.amount = Decimal("249.99")
    assert pattern_features(evidence, "delivery")["amount_bucket"] == "<250"


@pytest.mark.parametrize("case", CASES, ids=[case["case_id"] for case in CASES])
def test_complete_scenario_matches_gold_without_issuer_knowledge(case: dict) -> None:
    evidence = bundle(case)
    result = verify(evidence)
    decision = decide(result, evidence, MerchantPreferences(min_fight_amount=25))
    expected = "fight" if "hidden_signature" in case["gold"]["trap"] else case["gold"]["decision"]
    assert decision.decision == expected
    assert result.strategy == case["gold"]["strategy"]


def test_schema_round_trip_and_invalid_inputs() -> None:
    evidence = baseline("10.4")
    assert EvidenceBundle.model_validate_json(evidence.model_dump_json()) == evidence
    assert evidence.dispute.opened_at.tzinfo is not None
    with pytest.raises(ValidationError):
        MerchantPreferences(min_fight_amount="NaN")
    with pytest.raises(ValidationError):
        HistoricalWinRate(n=2, won=3)
    with pytest.raises(ValueError):
        evaluate("13.1", evidence)
    with pytest.raises(ValueError):
        evaluate("unknown", evidence)


def test_rulebook_contains_all_public_codes_and_no_issuer_policy() -> None:
    assert set(RULEBOOK) == {"10.4", "13.1", "13.3", "12.6.1", "13.2"}
    text = " ".join(rule.description for rule in RULEBOOK.values()).lower()
    assert "signature" not in text and "250" not in text
    for rule in RULEBOOK.values():
        assert K.REFUNDS in rule.required_evidence


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("No signature required", None),  # ParcelTrack's placeholder (eval run 2, D-1038)
        ("Signature not required", None),
        ("none", None),
        ("N/A", None),
        ("  ", None),
        (None, None),
        ("Avery Morgan", "Avery Morgan"),
        ("Nona Noel", "Nona Noel"),  # real names containing "no"/"none" prefixes survive
    ],
)
def test_signature_placeholder_is_not_a_signature(raw: str | None, expected: str | None) -> None:
    from disputedesk.schemas import DeliveryTracking

    row = DeliveryTracking(tracking_number="PT-1", status="delivered", signature_name=raw)
    assert row.signature_name == expected


def test_repeated_unsatisfiable_verdict_stalls_replanning() -> None:
    """F1 stop rule: the same unsatisfiable verdict twice in a row ends re-planning."""
    from disputedesk.agent.verifier import verify_evidence

    evidence = baseline("10.4")
    evidence.prior_transactions.transactions = evidence.prior_transactions.transactions[-1:]
    state = {"evidence": evidence.model_dump(mode="json")}
    first = verify_evidence(state)
    assert first["rule_result"]["status"] == "unsatisfiable" and not first["stalled"]
    second = verify_evidence(state | first)
    assert second["stalled"]


def test_repeated_missing_evidence_never_stalls() -> None:
    """A browser retry can still fetch missing evidence, so it keeps re-planning."""
    from disputedesk.agent.verifier import verify_evidence

    evidence = baseline("10.4")
    evidence.prior_transactions = None
    state = {"evidence": evidence.model_dump(mode="json")}
    first = verify_evidence(state)
    assert first["rule_result"]["status"] == "missing"
    assert not verify_evidence(state | first)["stalled"]
