"""G4: packet-bound HMAC approval and atomic, persistent, single-use submission permits."""

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from urllib.parse import parse_qs

from psycopg_pool import AsyncConnectionPool

from disputedesk.config import Settings
from disputedesk.events import emit
from disputedesk.schemas import Packet


class ApprovalError(RuntimeError):
    """Approval is missing, invalid, changed, or already consumed."""


def packet_hash(packet: Packet | dict) -> str:
    data = packet.model_dump(mode="json") if isinstance(packet, Packet) else packet
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()


def sign_token(secret: str, thread_id: str, digest: str, decision: str) -> str:
    message = f"{thread_id}|{digest}|{decision}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_signature(secret: str, thread_id: str, packet: Packet, token: str) -> None:
    expected = sign_token(secret, thread_id, packet_hash(packet), packet.decision)
    if not token or not hmac.compare_digest(expected, token):
        raise ApprovalError("Approval token does not match this thread, packet and decision")


async def consume_token(pool: AsyncConnectionPool, token: str, thread_id: str) -> None:
    digest = hashlib.sha256(token.encode()).hexdigest()
    async with pool.connection() as connection:
        cursor = await connection.execute(
            "INSERT INTO used_approval_tokens(token_sha256, thread_id) VALUES (%s,%s) "
            "ON CONFLICT DO NOTHING RETURNING token_sha256",
            (digest, thread_id),
        )
        if await cursor.fetchone() is None:
            raise ApprovalError("Approval token has already been used")


@dataclass
class SubmissionPermit:
    """Created by verified_permit; validates the exact outgoing form before spending a token."""

    response_url: str
    thread_id: str
    approved_json: str = field(repr=False)
    token: str = field(repr=False)
    secret: str = field(repr=False)
    pool: AsyncConnectionPool = field(repr=False)
    spent: bool = False

    async def authorize(self, url: str, body: str) -> None:
        packet = Packet.model_validate_json(self.approved_json)
        verify_signature(self.secret, self.thread_id, packet, self.token)
        if self.spent or url != self.response_url:
            raise ApprovalError("Submission is outside the approved response")
        actual = parse_qs(body, keep_blank_values=True)
        expected = {"decision": [packet.decision], "letter": [packet.letter]}
        if packet.evidence:
            expected["evidence"] = [e.category for e in packet.evidence]
            expected.update({"evidence_" + e.category: [e.text] for e in packet.evidence})

        # HTML form submission normalizes textarea line endings to CRLF.
        def normalize(values):
            return {
                k: [s.replace("\r\n", "\n").replace("\r", "\n") for s in v]
                for k, v in values.items()
            }

        actual, expected = normalize(actual), normalize(expected)
        # Unchecked textareas are submitted by HTML forms too; allow only empty ones.
        actual = {
            k: v
            for k, v in actual.items()
            if not (
                k.startswith("evidence_") and all(not x.strip() for x in v) and k not in expected
            )
        }
        if set(actual) != set(expected) or any(
            sorted(actual[k]) != sorted(v) for k, v in expected.items()
        ):
            raise ApprovalError("Outgoing form differs from the approved packet")
        await consume_token(self.pool, self.token, self.thread_id)
        self.spent = True
        emit("approval.token_consumed", {"thread_id": self.thread_id})


async def verified_permit(
    settings: Settings, pool: AsyncConnectionPool, thread_id: str, packet: Packet, token: str
) -> SubmissionPermit:
    verify_signature(settings.approval_secret.get_secret_value(), thread_id, packet, token)
    async with pool.connection() as connection:
        cursor = await connection.execute(
            "SELECT 1 FROM used_approval_tokens WHERE token_sha256=%s",
            (hashlib.sha256(token.encode()).hexdigest(),),
        )
        if await cursor.fetchone():
            raise ApprovalError("Approval token has already been used")
    return SubmissionPermit(
        settings.payport_url.rstrip("/") + f"/disputes/{packet.dispute_id}/respond",
        thread_id,
        packet.model_dump_json(),
        token,
        settings.approval_secret.get_secret_value(),
        pool,
    )
