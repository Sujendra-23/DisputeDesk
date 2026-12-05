"""Grounding unit tests: real value checks, no LLM or browser fakes needed."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest
from pydantic import BaseModel, create_model

from disputedesk.schemas import Refund
from disputedesk.security.grounding import (
    GroundingResult,
    appears,
    bind_order_reference,
    ground_model,
)


@pytest.mark.parametrize(
    "value,text,field,expected",
    [
        ("O-10023", "Order O-10023", "order_id", True),
        ("O-10023", "Order O-100234", "order_id", False),
        (Decimal("1249"), "$1,249.00", "total", True),
        (Decimal("1249"), "$1,249.01", "total", False),
        ("144 Cedar Lane", "Deliver to: 144 CEDAR Ln.", "shipping_address", True),
        ("14 4 Cedar Lane", "144 Cedar Lane", "shipping_address", False),
        ("delivered", "returned_to_sender", "status", False),
        (False, "Disputed no", "disputed", True),
        (True, "Disputed no", "disputed", False),
        (datetime(2026, 11, 16, 11, tzinfo=UTC), "2026-11-16T11:00:00", "created_at", True),
        (datetime(2026, 11, 16, 11, tzinfo=UTC), "2026-11-16T06:00:00-05:00", "created_at", True),
        (datetime(2026, 11, 16, tzinfo=UTC), "November 16, 2026", "created_at", True),
        (datetime(2026, 11, 16, 11, tzinfo=UTC), "2026-11-16T12:00:00", "created_at", False),
    ],
)
def test_normalized_value_grounding(value, text: str, field: str, expected: bool) -> None:
    assert appears(value, text, field) is expected


class SyntheticEvidence(BaseModel):
    order_id: str
    total: Decimal
    ip: str | None = None


def test_unfounded_optional_values_are_dropped_and_required_values_fail_closed() -> None:
    schema = create_model("SyntheticExtraction", evidence=(SyntheticEvidence | None, ...))
    response = schema.model_validate(
        {"evidence": {"order_id": "O-1", "total": "19", "ip": "invented"}}
    )
    result = ground_model(response, "Order O-1 Total $19.00", root_field="order_details")
    assert result.usable and not result.passed
    assert result.data == {"order_id": "O-1", "total": "19"}
    assert result.rejected == ["order_details.ip"]
    result = ground_model(response, "Order O-2 Total $19.00", root_field="order_details")
    assert not result.usable and result.data is None


def test_empty_lists_need_explicit_absence_evidence() -> None:
    schema = create_model("RefundExtraction", evidence=(list[Refund] | None, ...))
    response = schema(evidence=[])
    assert ground_model(response, "No refunds recorded.", root_field="refunds").passed
    result = ground_model(response, "Refund re_1 for $19.00", root_field="refunds")
    assert not result.usable and "refunds" in result.rejected


@pytest.mark.parametrize(
    "reference,orders,required,accepted",
    [
        (None, set(), True, False),
        ({"order_reference": "O-1", "charge_id": "ch_1"}, set(), True, True),
        ({"order_reference": "O-2", "charge_id": "ch_1"}, set(), True, False),
        ({"order_reference": "O-1", "charge_id": "ch_2"}, set(), True, False),
        (None, {"O-2"}, False, False),
        (None, {"O-1"}, False, True),
    ],
)
def test_grounded_values_cannot_be_attached_to_the_wrong_dispute(
    reference, orders, required, accepted
):
    original = GroundingResult(data={"order_id": "O-1", "charge_id": "ch_1"}, usable=True)
    result = bind_order_reference(
        original, order_ids=orders, reference=reference, require_reference=required
    )
    assert result.passed is accepted
    if not accepted:
        assert result.data is None and "association" in result.rejected


def test_distinct_orders_bound_to_charge_mapped_order() -> None:
    """D-0004 regression: the duplicate charge maps to O-80004, the model read O-00004."""
    from disputedesk.security.grounding import GroundingResult, bind_target_order

    wrong = GroundingResult(
        data=[{"charge_id": "ch_dup", "order": {"order_id": "O-00004"}}], usable=True
    )
    refused = bind_target_order(wrong, "O-80004")
    assert not refused.usable and refused.data is None and "association" in refused.rejected
    right = GroundingResult(
        data=[
            {"charge_id": "ch_dup", "order": {"order_id": "O-80004"}},
            {"charge_id": "ch_1", "order": {"order_id": "O-00004"}},
        ],
        usable=True,
    )
    kept = bind_target_order(right, "O-80004")
    assert kept.usable and [r["order"]["order_id"] for r in kept.data] == ["O-80004"]
