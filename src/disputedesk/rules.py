"""Public reason-code rulebook and deterministic evidence verification (§7.1).

This module has no LLM, database, synthetic-gold, or issuer imports. Preferences
and learned outcomes affect the terminal decision in agent/decider.py, while
RuleResult describes only what the collected evidence establishes.
"""

import re
from datetime import timedelta
from typing import Literal

from disputedesk.schemas import (
    EvidenceBundle,
    EvidenceKey,
    MerchantPreferences,
    OrderDetails,
    ReasonRule,
    RuleResult,
)

K = EvidenceKey
RULEBOOK: dict[str, ReasonRule] = {
    "10.4": ReasonRule(
        name="Fraud – card absent (simplified CE 3.0)",
        description=(
            "Check refunds first. View every customer-history page. Require two distinct "
            "undisputed prior transactions 120–365 days before the disputed order. Each "
            "must match at least two of IP, device ID, shipping address, account ID, with "
            "at least one IP or device match. Exclude the disputed order itself."
        ),
        required_evidence=[K.REFUNDS, K.ORDER_DETAILS, K.PRIOR_TRANSACTIONS],
    ),
    "13.1": ReasonRule(
        name="Merchandise not received",
        description=(
            "Check refunds and every shipment. All must be delivered no later than dispute "
            "opening, to the order address or an address requested by the customer before "
            "delivery. Check customer messages if an address differs."
        ),
        required_evidence=[K.REFUNDS, K.ORDER_DETAILS, K.DELIVERY_TRACKING],
    ),
    "13.3": ReasonRule(
        name="Not as described",
        description=(
            "Check refunds, order items, the product listing as of the order date, and return "
            "status. SKU and title must match; return status must be none. A received "
            "return without a qualifying prior refund cannot be challenged."
        ),
        required_evidence=[K.REFUNDS, K.ORDER_DETAILS, K.PRODUCT_DESCRIPTION, K.RETURN_STATUS],
    ),
    "12.6.1": ReasonRule(
        name="Duplicate processing",
        description=(
            "Check refunds. Map both the disputed and possible-duplicate charge to orders. "
            "Require different orders with different item lists; the same order without "
            "a qualifying refund cannot be challenged."
        ),
        required_evidence=[K.REFUNDS, K.DISTINCT_ORDERS],
    ),
    "13.2": ReasonRule(
        name="Cancelled recurring",
        description=(
            "Check refunds, subscription billing/cancellation records, customer cancellation "
            "messages, and usage logs. Require no cancellation request before billing from "
            "either source, and usage strictly after billing."
        ),
        required_evidence=[K.REFUNDS, K.SUBSCRIPTION, K.CANCELLATION_MESSAGES, K.USAGE_LOGS],
    ),
}
_STRATEGIES = {
    "10.4": "compelling_evidence",
    "13.1": "delivery",
    "13.3": "product_match",
    "12.6.1": "distinct_orders",
    "13.2": "recurring_usage",
}


def normalize_address(value: str) -> str:
    """Normalize punctuation, whitespace, case, and common street abbreviations."""
    aliases = {"ln": "lane", "rd": "road", "st": "street", "ave": "avenue", "apt": "apartment"}
    return " ".join(aliases.get(part, part) for part in re.findall(r"[a-z0-9]+", value.casefold()))


def _result(
    status: Literal["satisfied", "unsatisfiable", "missing"],
    strategy: str,
    explanation: str,
    missing: list[EvidenceKey] | None = None,
    contradictions: list[str] | None = None,
) -> RuleResult:
    if contradictions is None:
        contradictions = [explanation] if status == "unsatisfiable" else []
    return RuleResult(
        status=status,
        strategy=strategy,
        explanation=explanation,
        missing=list(dict.fromkeys(missing or [])),
        contradictions=contradictions,
    )


def _fraud(evidence: EvidenceBundle) -> RuleResult:
    strategy = "compelling_evidence"
    order, history = evidence.order_details, evidence.prior_transactions
    missing = ([K.ORDER_DETAILS] if order is None else []) + (
        [K.PRIOR_TRANSACTIONS] if history is None or not history.complete else []
    )
    if missing:
        return _result("missing", strategy, "Need order details and all history pages.", missing)
    distinct = {}
    for prior in history.transactions:
        if prior.order_id in distinct and prior != distinct[prior.order_id]:
            return _result(
                "missing",
                strategy,
                "Conflicting records for one prior transaction.",
                [K.PRIOR_TRANSACTIONS],
                ["Prior transaction records disagree."],
            )
        distinct[prior.order_id] = prior
    qualified = 0
    for prior in distinct.values():
        age = order.created_at - prior.created_at
        if (
            prior.order_id == order.order_id
            or prior.disputed
            or not timedelta(days=120) <= age <= timedelta(days=365)
        ):
            continue
        matches = {
            key
            for key in ("ip", "device_id", "account_id")
            if getattr(order, key) and getattr(order, key) == getattr(prior, key)
        }
        if (
            order.shipping_address
            and prior.shipping_address
            and normalize_address(order.shipping_address)
            == normalize_address(prior.shipping_address)
        ):
            matches.add("shipping_address")
        if len(matches) >= 2 and matches.intersection({"ip", "device_id"}):
            qualified += 1
    if qualified < 2:
        return _result(
            "unsatisfiable",
            strategy,
            f"Full history checked; only {qualified} qualifying prior transactions.",
        )
    return _result(
        "satisfied", strategy, f"{qualified} distinct prior transactions meet CE 3.0 conditions."
    )


def _delivery(evidence: EvidenceBundle) -> RuleResult:
    strategy, order = "delivery", evidence.order_details
    if order is None or not order.shipping_address or order.shipments is None:
        return _result(
            "missing",
            strategy,
            "Need order address and the complete shipment list.",
            [K.ORDER_DETAILS],
        )
    if not order.shipments:
        return _result("unsatisfiable", strategy, "No shipments were recorded for this order.")
    tracking = {}
    for row in evidence.delivery_tracking or []:
        if row.tracking_number in tracking and row != tracking[row.tracking_number]:
            return _result(
                "missing",
                strategy,
                "Tracking records disagree; fetch current tracking.",
                [K.DELIVERY_TRACKING],
                ["Conflicting tracking records."],
            )
        tracking[row.tracking_number] = row
    missing = []
    for ref in order.shipments:
        parcel = tracking.get(ref.tracking_number)
        if parcel is None:
            missing.append(K.DELIVERY_TRACKING)
            continue
        if parcel.status != "delivered":
            return _result(
                "unsatisfiable", strategy, f"Shipment {ref.tracking_number} is {parcel.status}."
            )
        if parcel.delivered_at is None or not parcel.delivery_address:
            missing.append(K.DELIVERY_TRACKING)
            continue
        if parcel.delivered_at > evidence.dispute.opened_at:
            return _result(
                "unsatisfiable", strategy, "A shipment was delivered after dispute opening."
            )
        if normalize_address(parcel.delivery_address) == normalize_address(order.shipping_address):
            continue
        messages = evidence.address_change_request
        if messages is None:
            missing.append(K.ADDRESS_CHANGE_REQUEST)
        elif not any(
            message.category.strip().casefold() == "address change"
            and message.address
            and normalize_address(message.address) == normalize_address(parcel.delivery_address)
            and message.date < parcel.delivered_at
            for message in messages
        ):
            return _result(
                "unsatisfiable",
                strategy,
                "Delivery address differs and no timely address-change request matches.",
            )
    if missing:
        return _result(
            "missing", strategy, "Fetch missing tracking or address-change messages.", missing
        )
    return _result(
        "satisfied",
        strategy,
        "Every shipment was delivered by dispute opening to a supported address.",
    )


def _product(evidence: EvidenceBundle) -> RuleResult:
    strategy, order = "product_match", evidence.order_details
    if evidence.return_status == "received":
        return _result(
            "unsatisfiable", strategy, "Return received without a qualifying prior refund."
        )
    missing = []
    if order is None or not order.items:
        missing.append(K.ORDER_DETAILS)
    if not evidence.product_description:
        missing.append(K.PRODUCT_DESCRIPTION)
    if evidence.return_status != "none":
        missing.append(K.RETURN_STATUS)
    if missing:
        return _result(
            "missing",
            strategy,
            "Need order items, historical listing, and final return status.",
            missing,
        )
    for item in order.items:
        listings = [
            row
            for row in evidence.product_description
            if row.sku == item.sku and row.as_of <= order.created_at
        ]
        if not listings:
            return _result(
                "missing",
                strategy,
                "No product listing valid as of the order date.",
                [K.PRODUCT_DESCRIPTION],
            )
        listing = max(listings, key=lambda row: row.as_of)
        if any(row.as_of == listing.as_of and row.title != listing.title for row in listings):
            return _result(
                "missing",
                strategy,
                "Product listing versions disagree at the same effective date.",
                [K.PRODUCT_DESCRIPTION],
                ["Conflicting historical product titles."],
            )
        if listing.title.strip() != item.title.strip():
            return _result(
                "unsatisfiable",
                strategy,
                "Order item title differs from the listing as of the order date.",
            )
    return _result(
        "satisfied",
        strategy,
        "Order SKU/title match the historical listing and no return is recorded.",
    )


def _item_list(order: OrderDetails) -> list[tuple]:
    return sorted((item.sku, item.title, item.quantity, item.price) for item in order.items or [])


def _duplicate(evidence: EvidenceBundle) -> RuleResult:
    strategy, dispute = "distinct_orders", evidence.dispute
    if not evidence.distinct_orders or not dispute.duplicate_charge_id:
        return _result(
            "missing",
            strategy,
            "Map both charge IDs to their complete orders.",
            [K.DISTINCT_ORDERS],
        )
    mapped = {}
    for payment in evidence.distinct_orders:
        if payment.charge_id in mapped and payment.order != mapped[payment.charge_id]:
            return _result(
                "missing",
                strategy,
                "Conflicting order mappings for one charge.",
                [K.DISTINCT_ORDERS],
            )
        mapped[payment.charge_id] = payment.order
    first, second = mapped.get(dispute.charge_id), mapped.get(dispute.duplicate_charge_id)
    if first is None or second is None or not first.items or not second.items:
        return _result(
            "missing",
            strategy,
            "Need both orders and their complete item lists.",
            [K.DISTINCT_ORDERS],
        )
    if dispute.order_reference and first.order_id != dispute.order_reference:
        return _result(
            "missing",
            strategy,
            "Charge mapping conflicts with the processor order reference.",
            [K.DISTINCT_ORDERS],
        )
    if first.order_id == second.order_id:
        return _result(
            "unsatisfiable",
            strategy,
            "Both charges map to the same order without a qualifying refund.",
        )
    if _item_list(first) == _item_list(second):
        return _result("unsatisfiable", strategy, "Different orders contain the same item list.")
    return _result(
        "satisfied", strategy, "Charges map to different orders with different item lists."
    )


def _recurring(evidence: EvidenceBundle) -> RuleResult:
    strategy, subscription = "recurring_usage", evidence.subscription
    if subscription is None:
        return _result(
            "missing",
            strategy,
            "Need subscription billing and cancellation records.",
            [K.SUBSCRIPTION],
        )
    cancellations = [row.date for row in subscription.cancel_requests or []] + [
        row.date
        for row in evidence.cancellation_messages or []
        if row.category.strip().casefold() == "cancellation request"
    ]
    if any(date < subscription.billing_date for date in cancellations):
        return _result("unsatisfiable", strategy, "A cancellation request predates billing.")
    missing = []
    if subscription.cancel_requests is None:
        missing.append(K.SUBSCRIPTION)
    if evidence.cancellation_messages is None:
        missing.append(K.CANCELLATION_MESSAGES)
    if evidence.usage_logs is None:
        missing.append(K.USAGE_LOGS)
    if missing:
        return _result(
            "missing", strategy, "Check both cancellation sources and usage logs.", missing
        )
    if not any(row.date > subscription.billing_date for row in evidence.usage_logs):
        return _result("unsatisfiable", strategy, "No usage occurred after the billing date.")
    return _result(
        "satisfied",
        strategy,
        "No pre-billing cancellation in either source, and post-billing usage exists.",
    )


def evaluate(
    reason_code: str,
    evidence: EvidenceBundle,
    prefs: MerchantPreferences | None = None,
    lessons: object | None = None,
) -> RuleResult:
    """Evaluate public evidence only; prefs/lessons are applied by the code decider.

    The optional policy arguments preserve the §7.1 interface. They cannot turn
    satisfied evidence into unsatisfiable evidence. Unread refund records must
    be fetched before ruling out the common credit-issued strategy.
    """
    if reason_code not in RULEBOOK or evidence.dispute.reason_code != reason_code:
        raise ValueError("Unsupported or inconsistent dispute reason code")
    refunds = evidence.refunds
    if refunds is None and evidence.order_details is not None:
        refunds = evidence.order_details.refunds
    if refunds is None:
        return _result(
            "missing",
            _STRATEGIES[reason_code],
            "Check refund records before deciding.",
            [K.REFUNDS],
        )
    if any(
        row.charge_id == evidence.dispute.charge_id
        and row.amount >= evidence.dispute.amount
        and row.created_at < evidence.dispute.opened_at
        for row in refunds
    ):
        return _result(
            "satisfied",
            "credit_issued",
            "A full credit for this charge was issued before dispute opening.",
        )
    order = evidence.order_details
    if order and (
        order.charge_id != evidence.dispute.charge_id
        or (evidence.dispute.order_reference and order.order_id != evidence.dispute.order_reference)
    ):
        return _result(
            "missing",
            _STRATEGIES[reason_code],
            "Order details do not match the disputed charge/reference.",
            [K.ORDER_DETAILS],
            ["Order-to-dispute association is inconsistent."],
        )
    evaluators = {
        "10.4": _fraud,
        "13.1": _delivery,
        "13.3": _product,
        "12.6.1": _duplicate,
        "13.2": _recurring,
    }
    return evaluators[reason_code](evidence)
