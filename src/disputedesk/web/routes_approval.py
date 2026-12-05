"""F3 approval page: the logged-in merchant approves, edits, or rejects the paused packet.

The page reads the paused run from the Postgres checkpointer. A POST first runs
the same token-issuing check the resume path uses (status must be
awaiting_approval; an edited letter must pass G9), then resumes the graph in the
background; the resume issues the G4 token bound to the exact approved packet.
"""

import re
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from disputedesk.agent.approval import issue_approval
from disputedesk.security.approval_token import ApprovalError
from disputedesk.security.output_check import OutputCheckError
from disputedesk.web.app import check_csrf, render, require_login
from disputedesk.web.routes_cases import THREAD_ID, dispute_of

router = APIRouter(dependencies=[Depends(require_login)])


async def paused_state(request: Request, thread_id: str) -> dict:
    if not THREAD_ID.fullmatch(thread_id):
        raise HTTPException(404)
    saver = AsyncPostgresSaver(request.app.state.pool)
    saved = await saver.aget_tuple({"configurable": {"thread_id": thread_id}})
    if saved is None:
        raise HTTPException(404, "Unknown run")
    return saved.checkpoint["channel_values"]


def screenshot_url(path: str | None) -> str | None:
    if path and re.fullmatch(r"screenshots/[A-Za-z0-9_-]{1,80}/\d{4}\.png", path):
        return "/" + path
    return None


@router.get("/approvals/{thread_id}")
async def approval_page(request: Request, thread_id: str, error: str | None = None) -> Response:
    state = await paused_state(request, thread_id)
    async with request.app.state.pool.connection() as connection:
        notes = await (
            await connection.execute(
                "SELECT type, payload FROM run_events WHERE thread_id = %s "
                "AND type LIKE 'guardrail.%%' ORDER BY id",
                (thread_id,),
            )
        ).fetchall()
    packet = state.get("packet") or {}
    for item in packet.get("evidence", []):
        for source in item.get("sources", []):
            source["screenshot_url"] = screenshot_url(source.get("screenshot"))
    return render(
        request,
        "approval.html",
        thread_id=thread_id,
        case_id=dispute_of(thread_id),
        status=state.get("status"),
        running=request.app.state.runner.running(thread_id),
        packet=packet,
        decision=state.get("decision") or {},
        customer_history=state.get("customer_history"),
        notes=notes,
        error=error,
    )


@router.post("/approvals/{thread_id}")
async def approval_action(
    request: Request,
    thread_id: str,
    action: str = Form(...),
    letter: str = Form(""),
    csrf: str = Form(""),
) -> Response:
    check_csrf(request, csrf)
    if action not in {"approve", "edit", "reject"}:
        raise HTTPException(422, "Unknown action")
    state = await paused_state(request, thread_id)
    edited = letter.replace("\r\n", "\n") if action == "edit" else None
    try:
        # Validate now so the merchant sees a refusal on this page, not in a background task.
        issue_approval(state, request.app.state.settings, action=action, edited_letter=edited)
    except (ApprovalError, OutputCheckError) as error:
        return RedirectResponse(
            f"/approvals/{thread_id}?error={quote(str(error)[:200])}", status_code=303
        )
    request.app.state.runner.resume(thread_id, reject=action == "reject", edited_letter=edited)
    return RedirectResponse(f"/cases/{dispute_of(thread_id)}?thread={thread_id}", status_code=303)
