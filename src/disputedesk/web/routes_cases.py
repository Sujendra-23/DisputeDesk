"""Dashboard, new-dispute intake, run buttons, live case view, and the events JSON API."""

import re
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response

from disputedesk.browser.session import BrowserSession
from disputedesk.memory.store import sync_outcomes
from disputedesk.rules import RULEBOOK
from disputedesk.web.app import check_csrf, render, require_login

router = APIRouter(dependencies=[Depends(require_login)])
DISPUTE_ID = re.compile(r"D-[A-Za-z0-9]+")
THREAD_ID = re.compile(r"D-[A-Za-z0-9]+-[0-9a-f]{12}")
REASON = re.compile(r"\b(10\.4|13\.1|13\.3|12\.6\.1|13\.2)\b")
AMOUNT = re.compile(r"\$([\d,]+\.\d{2})")


def dispute_of(thread_id: str) -> str:
    return thread_id.rsplit("-", 1)[0]


@router.get("/")
async def dashboard(request: Request) -> Response:
    async with request.app.state.pool.connection() as connection:
        cases = await (
            await connection.execute(
                "SELECT c.case_id, c.reason_code, c.amount, c.status, c.thread_id, c.decision, "
                "o.outcome FROM cases c LEFT JOIN case_outcomes o ON o.dispute_id = c.case_id "
                "ORDER BY c.case_id"
            )
        ).fetchall()
    runner = request.app.state.runner
    for row in cases:
        row["running"] = bool(row["thread_id"]) and runner.running(row["thread_id"])
        row["shown_status"] = row["outcome"] or row["status"]
    names = {code: rule.name for code, rule in RULEBOOK.items()}
    return render(request, "dashboard.html", cases=cases, reason_names=names)


@router.post("/disputes/check")
async def check_new_disputes(request: Request, csrf: str = Form("")) -> Response:
    """Read PayPort's needs-response queue (code-driven, read-only) and list new cases."""
    check_csrf(request, csrf)
    settings = request.app.state.settings
    async with BrowserSession(settings, thread_id="intake-check") as session:
        await session.goto(settings.payport_url.rstrip("/") + "/disputes?status=needs_response")
        rows = await session.page.eval_on_selector_all(
            'a[href^="/disputes/D-"]',
            "els => els.map(e => ({href: e.getAttribute('href'),"
            " text: (e.closest('tr, li') || e).innerText}))",
        )
    async with request.app.state.pool.connection() as connection:
        for row in rows:
            dispute = DISPUTE_ID.search(row["href"])
            reason, amount = REASON.search(row["text"]), AMOUNT.search(row["text"])
            if not (dispute and reason and amount):
                continue
            await connection.execute(
                "INSERT INTO cases(case_id, dispute_id, reason_code, amount, status) "
                "VALUES (%s, %s, %s, %s, 'new') ON CONFLICT (case_id) DO NOTHING",
                (
                    dispute[0],
                    dispute[0],
                    reason[1],
                    Decimal(amount[1].replace(",", "")),
                ),
            )
    return RedirectResponse("/", status_code=303)


@router.post("/cases/{case_id}/run")
async def run(request: Request, case_id: str, csrf: str = Form("")) -> Response:
    check_csrf(request, csrf)
    if not DISPUTE_ID.fullmatch(case_id):
        raise HTTPException(404)
    thread_id = request.app.state.runner.start(case_id)
    return RedirectResponse(f"/cases/{case_id}?thread={thread_id}", status_code=303)


@router.post("/outcomes/sync")
async def sync(request: Request, csrf: str = Form("")) -> Response:
    check_csrf(request, csrf)
    await sync_outcomes(request.app.state.settings)
    return RedirectResponse("/memory", status_code=303)


@router.get("/cases/{case_id}")
async def case_view(request: Request, case_id: str, thread: str | None = None) -> Response:
    if not DISPUTE_ID.fullmatch(case_id):
        raise HTTPException(404)
    async with request.app.state.pool.connection() as connection:
        threads = await (
            await connection.execute(
                "SELECT thread_id, min(ts) AS started FROM run_events "
                "WHERE thread_id LIKE %s GROUP BY thread_id ORDER BY started DESC",
                (case_id + "-%",),
            )
        ).fetchall()
    known = [row["thread_id"] for row in threads]
    if thread and thread not in known and not THREAD_ID.fullmatch(thread):
        raise HTTPException(404)
    selected = thread or (known[0] if known else None)
    async with request.app.state.pool.connection() as connection:
        case = await (
            await connection.execute(
                "SELECT reason_code, amount FROM cases WHERE case_id = %s", (case_id,)
            )
        ).fetchone()
    rule = RULEBOOK.get(case["reason_code"]) if case else None
    return render(
        request,
        "case.html",
        case_id=case_id,
        threads=known,
        thread=selected,
        case=case,
        reason_name=rule.name if rule else "",
    )


@router.get("/api/cases/{thread_id}/events")
async def events(request: Request, thread_id: str, after: int = 0) -> Response:
    if not THREAD_ID.fullmatch(thread_id):
        raise HTTPException(404)
    async with request.app.state.pool.connection() as connection:
        rows = await (
            await connection.execute(
                "SELECT id, ts, type, payload FROM run_events WHERE thread_id = %s AND id > %s "
                "AND type <> 'browser.snapshot' ORDER BY id LIMIT 500",
                (thread_id, after),
            )
        ).fetchall()
    return JSONResponse(
        {
            "running": request.app.state.runner.running(thread_id),
            "events": [
                {
                    "id": r["id"],
                    "ts": r["ts"].isoformat(),
                    "type": r["type"],
                    "payload": r["payload"],
                }
                for r in rows
            ],
        }
    )


@router.get("/screenshots/{thread_id}/{name}")
async def screenshot(thread_id: str, name: str) -> Response:
    """Serve only well-formed screenshot names from the screenshots folder (no traversal)."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", thread_id) or not re.fullmatch(r"\d{4}\.png", name):
        raise HTTPException(404)
    path = Path("screenshots") / thread_id / name
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, media_type="image/png")
