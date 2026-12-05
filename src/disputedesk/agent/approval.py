"""Checkpointed human approval, with a shared token issuer for CLI and future web routes."""

from langgraph.types import interrupt

from disputedesk.config import Settings
from disputedesk.events import emit
from disputedesk.schemas import Packet
from disputedesk.security.approval_token import ApprovalError, packet_hash, sign_token
from disputedesk.security.output_check import check_output


def resolve_approval(packet: Packet, decision: str, response: dict, settings: Settings) -> dict:
    action = response.get("action")
    if action == "reject":
        emit("approval.resolved", {"action": action})
        return {"status": "rejected_by_merchant"}
    if action not in {"approve", "edit"}:
        raise ApprovalError("Unknown approval action")
    if action == "edit":
        packet = packet.model_copy(update={"letter": response.get("edited_letter", "")})
    check_output(packet, decision, enabled=settings.guardrails == "on")
    digest = packet_hash(packet)
    from disputedesk.security.approval_token import verify_signature

    verify_signature(
        settings.approval_secret.get_secret_value(),
        response["thread_id"],
        packet,
        response.get("token", ""),
    )
    emit("approval.resolved", {"action": action, "packet_sha256": digest})
    return {
        "packet": packet.model_dump(mode="json"),
        "packet_sha256": digest,
        "approval": {"action": action, "token": response["token"]},
        "status": "approved",
    }


def issue_approval(
    state: dict, settings: Settings, *, action: str = "approve", edited_letter: str | None = None
) -> dict:
    """Trusted merchant entry point; future authenticated web route calls this same function."""
    if state.get("status") != "awaiting_approval":
        raise ApprovalError("This run is not waiting for merchant approval")
    response = {"action": action, "thread_id": state["thread_id"]}
    if action == "reject":
        return response
    packet = Packet.model_validate(state["packet"])
    if action == "edit":
        packet.letter = edited_letter or ""
        response["edited_letter"] = packet.letter
    check_output(packet, state["decision"]["decision"], enabled=settings.guardrails == "on")
    response["token"] = sign_token(
        settings.approval_secret.get_secret_value(),
        state["thread_id"],
        packet_hash(packet),
        packet.decision,
    )
    return response


def approval_node(state: dict, settings: Settings) -> dict:
    packet = Packet.model_validate(state["packet"])
    # Adapted from https://reference.langchain.com/python/langgraph/types/interrupt
    # — resume with Command on the same checkpointed thread; never submit before this pause.
    response = interrupt(
        {
            "type": "approval_request",
            "packet": state["packet"],
            "packet_sha256": state["packet_sha256"],
        }
    )
    if response.get("thread_id") != state["thread_id"]:
        raise ApprovalError("Approval belongs to another run")
    return resolve_approval(packet, state["decision"]["decision"], response, settings)
