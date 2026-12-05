"""Verify packet-bound human approval, submit through the real browser, confirm the portal.

The approved packet is typed into the processor form by code, field by field: the
model chooses research actions (F2), but never re-types text a merchant approved.
Each write passes the G5 action policy scoped to the permitted response form, and
the G4 permit compares the outgoing POST with the approved packet before sending.
"""

import re

from playwright.async_api import Page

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
            confirmation = await fill_approved_form(session, packet)
            if not confirmation:
                raise ApprovalError("No processor confirmation was observed")
            emit("submit.confirmed", {"confirmation": confirmation, "decision": packet.decision})
            return {"confirmation": confirmation, "status": "submitted"}
    except Exception as error:
        emit("guardrail.submit_refused", {"reason": type(error).__name__})
        return {"status": "submission_refused"}


async def fill_approved_form(session: BrowserSession, packet: Packet) -> str | None:
    """Type the approved decision, letter and evidence into the response form; submit once."""
    page: Page = session.page
    policy = session.policy
    form_url = policy.permit.response_url

    def allow(action: str) -> None:
        # Danger controls are allowed only inside the permitted response form (G5 + G4).
        policy.require_action(action, danger=True, action_url=form_url)

    allow("click")
    await page.locator(f'input[name="decision"][value="{packet.decision}"]').check()
    allow("fill")
    await page.locator('textarea[name="letter"]').fill(packet.letter)
    for item in packet.evidence:
        allow("click")
        await page.locator(f'input[name="evidence"][value="{item.category}"]').check()
        allow("fill")
        await page.locator(f'textarea[name="evidence_{item.category}"]').fill(item.text)
    screenshot = await session.screenshot()
    emit(
        "browser.action",
        {"action": "fill_approved_form", "url": page.url, "screenshot": screenshot},
    )
    allow("click")
    async with page.expect_navigation(wait_until="domcontentloaded"):
        await page.locator('form[action$="/respond"] [type="submit"]').click()
    screenshot = await session.screenshot()
    emit("browser.action", {"action": "submit", "url": page.url, "screenshot": screenshot})
    if not page.url.endswith(f"/disputes/{packet.dispute_id}/confirmation"):
        return None
    found = re.search(r"\bPP-[A-F0-9]{8}\b", await page.inner_text("body"))
    return found[0] if found else None
