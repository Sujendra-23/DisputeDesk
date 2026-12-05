"""ParcelTrack's public tracking search and detailed shipment timelines."""

from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from mocksites.common import render

router = APIRouter()


@router.get("/track", response_model=None)
def track(request: Request, n: str = "") -> HTMLResponse | RedirectResponse:
    if n.strip():
        return RedirectResponse("/track/" + quote(n.strip(), safe=""), status_code=303)
    return render(request, "search")


@router.get("/track/{tracking_number}")
def shipment(request: Request, tracking_number: str) -> HTMLResponse:
    for case in request.app.state.store.cases():
        for row in case["carrier"]["shipments"]:
            if row["tracking_number"] == tracking_number:
                return render(request, "shipment", shipment=row)
    raise HTTPException(404, "Tracking number not found. Check the number and search again.")
