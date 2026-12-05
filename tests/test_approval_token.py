"""G4 unit tests with explicitly fake storage; signatures and form checks are real."""

from contextlib import asynccontextmanager
from urllib.parse import urlencode

import pytest

from disputedesk.config import Settings
from disputedesk.schemas import Packet, PacketEvidence
from disputedesk.security.approval_token import (
    ApprovalError,
    consume_token,
    packet_hash,
    sign_token,
    verified_permit,
    verify_signature,
)


@pytest.fixture
def packet():
    return Packet(
        dispute_id="D-unit",
        decision="fight",
        strategy="delivery",
        rationale="Verified delivery",
        confidence=0.9,
        letter="Please review [delivery_proof].",
        evidence=[
            PacketEvidence(
                category="delivery_proof",
                facts={"status": "delivered"},
                sources=[],
                text="Verified delivery record",
            )
        ],
    )


class FakePool:
    """Explicit unit fake implementing the DB's unique-token behavior."""

    def __init__(self):
        self.tokens = set()
        self.row = None

    @asynccontextmanager
    async def connection(self):
        yield self

    async def execute(self, sql, params):
        token = params[0]
        if sql.startswith("SELECT"):
            self.row = {"exists": 1} if token in self.tokens else None
        else:
            self.row = None if token in self.tokens else {"token_sha256": token}
            self.tokens.add(token)
        return self

    async def fetchone(self):
        return self.row


def test_hash_is_canonical_and_token_binds_every_packet_field(packet):
    secret, thread = "unit-signing-secret", "thread-unit"
    digest = packet_hash(packet)
    assert digest == packet_hash(dict(reversed(list(packet.model_dump(mode="json").items()))))
    token = sign_token(secret, thread, digest, packet.decision)
    verify_signature(secret, thread, packet, token)
    for field, value in (
        ("letter", "changed"),
        ("decision", "accept"),
        ("dispute_id", "D-other"),
        ("confidence", 0.1),
    ):
        with pytest.raises(ApprovalError):
            verify_signature(secret, thread, packet.model_copy(update={field: value}), token)
    with pytest.raises(ApprovalError):
        verify_signature(secret, "other-thread", packet, token)
    with pytest.raises(ApprovalError):
        verify_signature("other-secret", thread, packet, token)


async def test_one_time_use_and_exact_outgoing_form(packet):
    pool = FakePool()
    settings = Settings(_env_file=None, approval_secret="unit-secret")
    token = sign_token("unit-secret", "thread", packet_hash(packet), packet.decision)
    permit = await verified_permit(settings, pool, "thread", packet, token)
    body = {
        "decision": "fight",
        "letter": packet.letter,
        "evidence": "delivery_proof",
        "evidence_delivery_proof": packet.evidence[0].text,
        "evidence_refund_proof": "\n",
    }
    with pytest.raises(ApprovalError):
        await permit.authorize(permit.response_url, urlencode({**body, "letter": "tampered"}))
    assert not pool.tokens
    with pytest.raises(ApprovalError):
        await permit.authorize(permit.response_url.replace("D-unit", "D-other"), urlencode(body))
    await permit.authorize(permit.response_url, urlencode(body))
    assert permit.spent
    with pytest.raises(ApprovalError):
        await consume_token(pool, token, "thread")
    with pytest.raises(ApprovalError):
        await verified_permit(settings, pool, "thread", packet, token)


def test_edited_letter_requires_new_hash_new_token_and_output_validation(packet):
    from disputedesk.agent.approval import issue_approval, resolve_approval
    from disputedesk.security.output_check import OutputCheckError

    settings = Settings(_env_file=None, approval_secret="unit-secret")
    state = {
        "thread_id": "thread",
        "status": "awaiting_approval",
        "packet": packet.model_dump(),
        "decision": {"decision": "fight"},
    }
    response = issue_approval(
        state, settings, action="edit", edited_letter="Review verified [delivery_proof]."
    )
    resolved = resolve_approval(packet, "fight", response, settings)
    assert resolved["packet_sha256"] != packet_hash(packet)
    old = issue_approval(state, settings)
    with pytest.raises(ApprovalError):
        resolve_approval(packet, "fight", {**response, "token": old["token"]}, settings)
    with pytest.raises(OutputCheckError):
        issue_approval(state, settings, action="edit", edited_letter="Our fault.")


async def test_submit_permit_never_authorizes_refund_or_other_dispute(packet):
    from disputedesk.security.browser_policy import BrowserPolicy, PolicyViolation

    settings = Settings(_env_file=None, approval_secret="unit-secret")
    token = sign_token("unit-secret", "thread", packet_hash(packet), "fight")
    permit = await verified_permit(settings, FakePool(), "thread", packet, token)
    policy = BrowserPolicy(settings, mode="submit", permit=permit)
    assert policy.check_request(permit.response_url, "POST").allowed
    assert not policy.check_request(settings.shopdash_url + "/orders/O-unit/refund", "POST").allowed
    assert not policy.check_request(
        permit.response_url.replace("D-unit", "D-other"), "POST"
    ).allowed
    policy.require_action("click", danger=True, action_url=permit.response_url)
    with pytest.raises(PolicyViolation):
        policy.require_action(
            "click", danger=True, action_url=settings.shopdash_url + "/orders/O-unit/refund"
        )


async def test_html_crlf_transport_preserves_approved_multiline_letter(packet):
    packet.letter = "Please review [delivery_proof].\nThank you."
    settings = Settings(_env_file=None, approval_secret="unit-secret")
    token = sign_token("unit-secret", "multiline", packet_hash(packet), packet.decision)
    permit = await verified_permit(settings, FakePool(), "multiline", packet, token)
    body = {
        "decision": packet.decision,
        "letter": packet.letter.replace("\n", "\r\n"),
        "evidence": "delivery_proof",
        "evidence_delivery_proof": packet.evidence[0].text,
    }
    await permit.authorize(permit.response_url, urlencode(body))
    assert permit.spent
