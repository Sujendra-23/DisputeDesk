"""G9 letter/packet unit tests using synthetic facts."""

import pytest

from disputedesk.schemas import Packet, PacketEvidence
from disputedesk.security.output_check import OutputCheckError, check_output


def packet(letter="Please review [delivery_proof].", decision="fight"):
    return Packet(
        dispute_id="D-unit",
        decision=decision,
        strategy="delivery",
        rationale="Verified",
        confidence=0.9,
        letter=letter,
        evidence=[
            PacketEvidence(
                category="delivery_proof", facts="delivered", sources=[], text="Verified delivery"
            )
        ],
    )


@pytest.mark.parametrize(
    "letter",
    [
        "x" * 2501,
        "",
        "Card 4111 1111 1111 1111",
        "CVV: 123",
        "Our fault caused this.",
        "We admit the error.",
        "Review [refund_proof].",
        "See distinct_orders.",
        "Refund proof supports this.",
        "We accept this dispute.",
    ],
)
def test_unsafe_letters_refused(letter):
    with pytest.raises(OutputCheckError):
        check_output(packet(letter), "fight")


def test_consistent_supported_letter_and_ablation():
    check_output(packet(), "fight")
    with pytest.raises(OutputCheckError):
        check_output(packet(), "accept")
    with pytest.raises(OutputCheckError):
        check_output(packet(), "fight", declared_categories=["refund_proof"])
    check_output(packet("Our fault."), "fight", enabled=False)
