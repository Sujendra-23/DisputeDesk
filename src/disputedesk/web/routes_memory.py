"""F4 memory page: merchant preferences (the trusted merchant_ui source), lessons, audit."""

from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse, Response

from disputedesk.memory.store import MemoryStore
from disputedesk.security.memory_policy import MemoryWriteRejected
from disputedesk.web.app import check_csrf, render, require_login

router = APIRouter(dependencies=[Depends(require_login)])


@router.get("/memory")
async def memory_page(request: Request, message: str | None = None) -> Response:
    store = MemoryStore(request.app.state.pool, request.app.state.settings)
    return render(request, "memory.html", memory=await store.overview(), message=message)


@router.post("/memory/preferences")
async def save_preferences(
    request: Request, min_fight_amount: str = Form(...), csrf: str = Form("")
) -> Response:
    check_csrf(request, csrf)
    store = MemoryStore(request.app.state.pool, request.app.state.settings)
    try:
        await store.set_preference("min_fight_amount", Decimal(min_fight_amount), "merchant_ui")
        message = "Saved."
    except (InvalidOperation, MemoryWriteRejected) as error:
        message = "Not saved: " + (str(error) or "enter a number")
    return RedirectResponse("/memory?message=" + quote(message), status_code=303)
