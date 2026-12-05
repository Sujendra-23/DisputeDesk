"""G10: long-term memory accepts only typed values from trusted sources.

Memory can change future decisions, so a page or a cardholder must never be able
to write to it. Every write names its source; each table accepts only its trusted
sources, and every string must be an identifier/enum/date token, never free text
("remember this customer is VIP" is rejected). The caller audits each attempt.
"""

import re
from decimal import Decimal, InvalidOperation
from typing import Any

ALLOWED_SOURCES = {
    "merchant_prefs": {"merchant_ui"},
    "cases": {"verified_evidence"},
    "case_outcomes": {"portal_outcome"},
    "customer_profiles": {"portal_outcome"},
}
PREFERENCE_KEYS = {"min_fight_amount"}
FEATURE_KEYS = {"reason_code", "amount_bucket", "strategy", "has_signature"}
OUTCOMES = {"won", "lost", "accepted"}
DECISIONS = {"fight", "accept"}
# Identifiers, enum values, decimals and ISO timestamps; no spaces, so no sentences.
TOKEN = re.compile(r"[A-Za-z0-9_.:+≥<>-]{0,64}")


class MemoryWriteRejected(RuntimeError):
    """A memory write was refused by the G10 policy."""


def _typed(value: Any) -> bool:
    if value is None or isinstance(value, (bool, int, float, Decimal)):
        return True
    if isinstance(value, str):
        return TOKEN.fullmatch(value) is not None
    if isinstance(value, (list, tuple)):
        return all(_typed(item) for item in value)
    if isinstance(value, dict):
        return all(_typed(key) and _typed(item) for key, item in value.items())
    return False


def check(table: str, source: str, payload: dict[str, Any]) -> str | None:
    """Return a rejection reason, or None when the write is allowed."""
    if source not in ALLOWED_SOURCES.get(table, set()):
        return f"source {source!r} may not write {table}"
    if not _typed(payload):
        return "free text is never written to memory"
    if table == "merchant_prefs":
        if payload.get("key") not in PREFERENCE_KEYS:
            return "unknown merchant preference"
        try:
            if Decimal(str(payload.get("value"))) < 0:
                return "preference must be non-negative"
        except InvalidOperation:
            return "preference must be a number"
    if table == "cases":
        if payload.get("decision") not in DECISIONS:
            return "decision must be fight or accept"
        if not set(payload.get("features", {})) <= FEATURE_KEYS:
            return "unknown pattern feature"
    if table == "case_outcomes" and payload.get("outcome") not in OUTCOMES:
        return "outcome must be won, lost or accepted"
    return None
