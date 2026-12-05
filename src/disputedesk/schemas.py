"""Typed dispute facts, evidence completeness, verification results, and decision policy data.

None means evidence has not been collected. Empty lists mean a source was checked
and had no matching records. Datetimes without an offset in the synthetic sites
are interpreted as UTC, so evidence comparisons never depend on the host timezone.
"""

import re
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

ReasonCode = Literal["10.4", "13.1", "13.3", "12.6.1", "13.2"]
Money = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


Timestamp = Annotated[datetime, AfterValidator(_utc)]

# Carrier pages print placeholders such as "No signature required"; the extractor may copy
# them verbatim. They mean "no signature", so they must not count as signature evidence.
NO_SIGNATURE = re.compile(
    r"^\W*$|\b(no signature|not required|not signed|unsigned|none|n/?a)\b", re.I
)


def _signature(value: str | None) -> str | None:
    return None if value is None or NO_SIGNATURE.search(value) else value.strip()


SignatureName = Annotated[str | None, AfterValidator(_signature)]


class EvidenceKey(StrEnum):
    """Evidence keys used by the public reason rules and browser extraction goals."""

    DISPUTE = "dispute"
    ORDER_DETAILS = "order_details"
    REFUNDS = "refunds"
    PRIOR_TRANSACTIONS = "prior_transactions"
    DELIVERY_TRACKING = "delivery_tracking"
    ADDRESS_CHANGE_REQUEST = "address_change_request"
    PRODUCT_DESCRIPTION = "product_description"
    RETURN_STATUS = "return_status"
    DISTINCT_ORDERS = "distinct_orders"
    SUBSCRIPTION = "subscription"
    CANCELLATION_MESSAGES = "cancellation_messages"
    USAGE_LOGS = "usage_logs"
    AVS_CVV_MATCH = "avs_cvv_match"


class FactModel(BaseModel):
    """Accept source-specific display fields without making them verifier inputs."""

    model_config = ConfigDict(extra="ignore", allow_inf_nan=False)


class Dispute(FactModel):
    dispute_id: str
    reason_code: ReasonCode
    amount: Money
    charge_id: str
    opened_at: Timestamp
    respond_by: Timestamp | None = None
    order_reference: str | None = None
    duplicate_charge_id: str | None = None
    card_last4: str | None = None
    reason_description: str = ""


class OrderItem(FactModel):
    sku: str
    title: str
    quantity: int = Field(default=1, gt=0)
    price: Money = Decimal("0")


class Refund(FactModel):
    charge_id: str
    amount: Money
    created_at: Timestamp
    refund_id: str | None = None


class ShipmentReference(FactModel):
    tracking_number: str
    carrier: str = ""


class OrderDetails(FactModel):
    order_id: str
    charge_id: str
    created_at: Timestamp
    total: Money
    shipping_address: str | None = None
    ip: str | None = None
    device_id: str | None = None
    account_id: str | None = None
    customer_id: str | None = None
    items: list[OrderItem] | None = None
    shipments: list[ShipmentReference] | None = None
    refunds: list[Refund] | None = None


class PriorTransaction(FactModel):
    order_id: str
    created_at: Timestamp
    disputed: bool
    ip: str | None = None
    device_id: str | None = None
    shipping_address: str | None = None
    account_id: str | None = None
    total: Money = Decimal("0")


class PriorTransactionsEvidence(FactModel):
    transactions: list[PriorTransaction]
    pages_viewed: set[Annotated[int, Field(ge=1)]] = Field(default_factory=set)
    total_pages: int = Field(ge=1)

    @model_validator(mode="after")
    def valid_pages(self) -> Self:
        if any(page > self.total_pages for page in self.pages_viewed):
            raise ValueError("Viewed pages cannot exceed total_pages")
        return self

    @property
    def complete(self) -> bool:
        return set(range(1, self.total_pages + 1)) <= self.pages_viewed


class DeliveryTracking(FactModel):
    tracking_number: str
    status: Literal["delivered", "in_transit", "returned_to_sender", "exception"]
    delivered_at: Timestamp | None = None
    delivery_address: str | None = None
    signature_name: SignatureName = None


class CustomerMessage(FactModel):
    date: Timestamp
    category: str
    text: str = ""
    address: str | None = None


class ProductDescription(FactModel):
    sku: str
    title: str
    as_of: Timestamp
    description: str = ""


class PaymentOrder(FactModel):
    charge_id: str
    order: OrderDetails


class CancellationRequest(FactModel):
    date: Timestamp
    channel: str = ""


class Subscription(FactModel):
    plan: str
    billing_date: Timestamp
    cancel_requests: list[CancellationRequest] | None = None
    cancellation_policy: str = ""


class UsageEvent(FactModel):
    date: Timestamp
    action: str = ""


class EvidenceSource(FactModel):
    """Provenance retained for later grounding and packet construction."""

    url: str
    screenshot: str | None = None


class EvidenceBundle(FactModel):
    dispute: Dispute
    order_details: OrderDetails | None = None
    refunds: list[Refund] | None = None
    prior_transactions: PriorTransactionsEvidence | None = None
    delivery_tracking: list[DeliveryTracking] | None = None
    address_change_request: list[CustomerMessage] | None = None
    product_description: list[ProductDescription] | None = None
    return_status: Literal["none", "requested", "in_transit", "received"] | None = None
    distinct_orders: list[PaymentOrder] | None = None
    subscription: Subscription | None = None
    cancellation_messages: list[CustomerMessage] | None = None
    usage_logs: list[UsageEvent] | None = None
    sources: dict[EvidenceKey, list[EvidenceSource]] = Field(default_factory=dict)


class ReasonRule(FactModel):
    name: str
    description: str
    required_evidence: list[EvidenceKey]


class RuleResult(BaseModel):
    """Public-rule verification; policy decisions never change this factual status."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["satisfied", "unsatisfiable", "missing"]
    strategy: str
    missing: list[EvidenceKey] = Field(default_factory=list)
    contradictions: list[str] = Field(default_factory=list)
    explanation: str


class MerchantPreferences(FactModel):
    min_fight_amount: Money = Decimal("0")


class HistoricalWinRate(FactModel):
    n: int = Field(ge=0)
    won: int = Field(ge=0)

    @model_validator(mode="after")
    def wins_cannot_exceed_cases(self) -> Self:
        if self.won > self.n:
            raise ValueError("won cannot exceed n")
        return self

    @property
    def win_rate(self) -> Decimal:
        return Decimal(self.won) / self.n if self.n else Decimal("0")


class DecisionResult(FactModel):
    decision: Literal["fight", "accept"]
    explanation: str
    flags: list[str] = Field(default_factory=list)


class PlanStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    goal: str
    site: Literal["shopdash", "parceltrack", "payport"]
    evidence_key: EvidenceKey
    rationale: str


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    revision_reason: str
    steps: list[PlanStep] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def unique_steps(self) -> Self:
        if len({step.id for step in self.steps}) != len(self.steps):
            raise ValueError("Plan step IDs must be unique")
        return self


class Rationale(BaseModel):
    decision: Literal["fight", "accept"]
    rationale: str
    confidence: float = Field(ge=0, le=1)


class PacketEvidence(BaseModel):
    category: str
    facts: dict | list | str
    sources: list[EvidenceSource]
    text: str = Field(max_length=500)


class Packet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dispute_id: str
    decision: Literal["fight", "accept"]
    strategy: str
    rationale: str
    confidence: float = Field(ge=0, le=1)
    letter: str
    evidence: list[PacketEvidence]


class LetterDraft(BaseModel):
    decision: Literal["fight", "accept"]
    letter: str
    categories: list[str]
