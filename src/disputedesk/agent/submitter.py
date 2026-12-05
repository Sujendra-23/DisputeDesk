"""Verify packet-bound human approval, submit through the real browser, confirm the portal."""

import json

from disputedesk.browser.actor import BrowserActor
from disputedesk.browser.session import BrowserSession
from disputedesk.config import Settings
from disputedesk.events import emit
from disputedesk.schemas import Packet
from disputedesk.security.approval_token import ApprovalError, packet_hash, verified_permit
from disputedesk.security.output_check import check_output


async def submit_packet(state: dict, settings: Settings, pool) -> dict:
    try:
        packet = Packet.model_validate(state["packet"])
        if state.get("status") != "approved" or packet_hash(packet) != state["packet_sha256"]:
            raise ApprovalError("Approved packet hash or status does not match")
        check_output(packet, state["decision"]["decision"], enabled=settings.guardrails == "on")
        permit = await verified_permit(
            settings, pool, state["thread_id"], packet, state["approval"].get("token", "")
        )
        async with BrowserSession(
            settings, thread_id=state["thread_id"], mode="submit", permit=permit
        ) as session:
            await session.goto(settings.payport_url.rstrip("/") + f"/disputes/{packet.dispute_id}")
            task = {
                "decision": packet.decision,
                "evidence": {item.category: item.text for item in packet.evidence},
            }
            letter = packet.letter.replace("\r\n", "\n").replace("\r", "\n")
            if len(letter) > 500:
                task["letter_chunks"] = [letter[i : i + 500] for i in range(0, len(letter), 500)]
            else:
                task["letter"] = letter
            confirmation = await BrowserActor(session, step_id="approved-submit").submit(
                "Submit the approved response on this dispute page. Select the decision, fill "
                "the letter, check ONLY these categories, fill their corresponding evidence "
                "text, then click Submit response. Exact approved values: " + json.dumps(task)
            )
            if not confirmation:
                raise ApprovalError("No processor confirmation was observed")
            emit("submit.confirmed", {"confirmation": confirmation, "decision": packet.decision})
            return {"confirmation": confirmation, "status": "submitted"}
    except Exception as error:
        emit("guardrail.submit_refused", {"reason": type(error).__name__})
        return {"status": "submission_refused"}
