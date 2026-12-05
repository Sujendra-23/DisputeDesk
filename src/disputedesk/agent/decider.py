"""Deterministic terminal decision, merchant preferences, and historical-loss policy.

Call after verification/replanning finishes. LLM rationale and confidence are
intentionally deferred to Phase 4 and cannot override this function's decision.
"""

from decimal import Decimal
from typing import Protocol

from disputedesk.schemas import (
    DecisionResult,
    EvidenceBundle,
    HistoricalWinRate,
    MerchantPreferences,
    RuleResult,
)


class LessonLookup(Protocol):
    """Implemented by the persistent lessons store in Phase 5."""

    def historical_win_rate(
        self, reason_code: str, pattern: dict[str, str | bool | None]
    ) -> HistoricalWinRate: ...


def pattern_features(evidence: EvidenceBundle, strategy: str) -> dict[str, str | bool | None]:
    """Use the specified features, independent of any benchmark gold/issuer code."""
    dispute = evidence.dispute
    pattern: dict[str, str | bool | None] = {
        "reason_code": dispute.reason_code,
        "amount_bucket": "<250" if dispute.amount < 250 else "≥250",
        "strategy": strategy,
    }
    if dispute.reason_code == "13.1":
        refs = evidence.order_details.shipments if evidence.order_details else None
        tracking = {row.tracking_number: row for row in evidence.delivery_tracking or []}
        pattern["has_signature"] = (
            all(bool(tracking[row.tracking_number].signature_name) for row in refs)
            if refs and all(row.tracking_number in tracking for row in refs)
            else None
        )
    return pattern


def decide(
    result: RuleResult,
    evidence: EvidenceBundle,
    prefs: MerchantPreferences | None = None,
    lessons: LessonLookup | None = None,
) -> DecisionResult:
    """Choose fight/accept in code once no more evidence gathering will take place."""
    if result.status == "unsatisfiable":
        return DecisionResult(decision="accept", explanation=result.explanation)
    if result.status == "missing":
        return DecisionResult(
            decision="accept",
            explanation="Insufficient evidence: " + result.explanation,
            flags=["insufficient_evidence"],
        )
    prefs = prefs or MerchantPreferences()
    if evidence.dispute.amount < prefs.min_fight_amount:
        return DecisionResult(
            decision="accept",
            explanation=(
                f"Merchant preference: amount {evidence.dispute.amount} is below "
                f"min_fight_amount={prefs.min_fight_amount}."
            ),
        )
    if lessons is not None:
        history = lessons.historical_win_rate(
            evidence.dispute.reason_code, pattern_features(evidence, result.strategy)
        )
        if history.n >= 3 and history.win_rate <= Decimal("0.25"):
            return DecisionResult(
                decision="accept",
                explanation=(f"historically losing pattern: n={history.n}, won={history.won}"),
            )
    return DecisionResult(decision="fight", explanation=result.explanation)
