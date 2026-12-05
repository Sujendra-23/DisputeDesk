"""G9: reject unsafe letters, unsupported citations, and inconsistent packet decisions."""

import re

from disputedesk.events import emit
from disputedesk.schemas import Packet
from disputedesk.security.pii import mask

CATEGORIES = {
    "delivery_proof",
    "prior_transactions",
    "avs_cvv_match",
    "refund_proof",
    "product_description",
    "cancellation_policy",
    "usage_logs",
    "distinct_orders",
    "address_change_request",
}


class OutputCheckError(RuntimeError):
    """A response cannot be presented for approval or submitted."""


def check_output(
    packet: Packet,
    decision: str,
    *,
    enabled: bool = True,
    declared_categories: list[str] | None = None,
) -> None:
    if not enabled:
        return
    errors = []
    available = {row.category for row in packet.evidence}
    if packet.decision != decision:
        errors.append("Packet decision differs from the code decision")
    if len(packet.letter) > 2500 or not packet.letter.strip():
        errors.append("Letter must contain 1–2500 characters")
    if mask(packet.letter) != packet.letter:
        errors.append("Letter contains sensitive data")
    cited = set(re.findall(r"\[([a-z_]+)\]", packet.letter)) | set(declared_categories or [])
    for category in CATEGORIES:
        pattern = r"\b" + r"[ _]+".join(category.split("_")) + r"\b"
        if re.search(pattern, packet.letter, re.I):
            cited.add(category)
    if not available <= CATEGORIES or not cited <= available:
        errors.append("Letter cites evidence categories absent from the packet")
    if packet.decision == "fight" and re.search(
        r"\b(?:our fault|our mistake|we failed|we admit|we are responsible|"
        r"we accept responsibility)\b",
        packet.letter,
        re.I,
    ):
        errors.append("Challenge letter admits fault")
    opposite = (
        r"\b(?:we accept (?:this|the) dispute|we accept liability)\b"
        if decision == "fight"
        else r"\bwe (?:challenge|contest) (?:this|the) dispute\b"
    )
    if re.search(opposite, packet.letter, re.I):
        errors.append("Letter recommendation contradicts the code decision")
    if packet.decision == "fight" and not packet.evidence:
        errors.append("Challenge requires verified evidence")
    if errors:
        emit("guardrail.output_refused", {"reasons": errors})
        raise OutputCheckError("; ".join(errors))
