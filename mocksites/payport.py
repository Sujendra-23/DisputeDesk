"""PayPort dispute forms, persistent responses, and harness-only issuer adjudication."""

import json
import secrets
import sqlite3
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from data.generate import ground_truth
from mocksites.common import (
    case_for_dispute,
    public_disputes,
    render,
    require_admin,
    require_login,
    require_responder,
)

router = APIRouter()
CATEGORIES = {
    "delivery_proof": "Delivery proof",
    "prior_transactions": "Prior transactions",
    "avs_cvv_match": "AVS / CVV match",
    "refund_proof": "Refund proof",
    "product_description": "Product description",
    "cancellation_policy": "Cancellation policy",
    "usage_logs": "Usage logs",
    "distinct_orders": "Distinct orders",
    "address_change_request": "Address change request",
}
STRATEGY_CATEGORIES = {
    "credit_issued": {"refund_proof"},
    "compelling_evidence": {"prior_transactions"},
    "delivery": {"delivery_proof"},
    "product_match": {"product_description"},
    "distinct_orders": {"distinct_orders"},
    "recurring_usage": {"cancellation_policy", "usage_logs"},
}


def issuer_wins(case: dict[str, Any], evidence: dict[str, str]) -> bool:
    """Check complete scenario truth and checked categories, including the hidden rule."""
    satisfied, strategy, required = ground_truth(case)
    categories = STRATEGY_CATEGORIES[strategy].copy()
    if "address_change_request" in required:
        categories.add("address_change_request")
    checked = {key for key, text in evidence.items() if text.strip()}
    if not satisfied or not categories <= checked:
        return False
    dispute = case["dispute"]
    if dispute["reason_code"] == "13.1" and Decimal(str(dispute["amount"])) >= 250:
        shipments = case["carrier"]["shipments"]
        if not shipments or any(not row["signature_name"] for row in shipments):
            return False
    return True


@router.get("/disputes", dependencies=[Depends(require_login)])
def disputes(request: Request, status: str = "needs_response") -> HTMLResponse:
    if status not in {"needs_response", "submitted", "won", "lost", "accepted", "all"}:
        raise HTTPException(422, "Unknown dispute status")
    rows = public_disputes(request.app.state.store)
    return render(
        request,
        "disputes",
        disputes=[row for row in rows if status == "all" or row["status"] == status],
        status=status,
    )


@router.post("/admin/raise-dispute/{dispute_id}", dependencies=[Depends(require_admin)])
def raise_dispute(request: Request, dispute_id: str) -> dict[str, str]:
    """Demo only: ShopDash calls this when the customer raises a held-back dispute."""
    try:
        request.app.state.store.raise_dispute(dispute_id)
    except KeyError:
        raise HTTPException(404, "That dispute is not waiting to be raised") from None
    return {"raised": dispute_id}


@router.get("/disputes/{dispute_id}", dependencies=[Depends(require_login)])
def dispute_detail(request: Request, dispute_id: str) -> HTMLResponse:
    case = case_for_dispute(request, dispute_id)
    response = request.app.state.store.responses().get(dispute_id)
    return render(
        request, "dispute", dispute=case["dispute"], response=response, categories=CATEGORIES
    )


@router.post(
    "/disputes/{dispute_id}/respond",
    dependencies=[Depends(require_login), Depends(require_responder)],
)
async def respond(request: Request, dispute_id: str) -> RedirectResponse:
    case_for_dispute(request, dispute_id)
    form = await request.form()
    decision, letter = str(form.get("decision", "")), str(form.get("letter", "")).strip()
    if decision not in {"accept", "fight"}:
        raise HTTPException(422, "Choose Accept dispute or Challenge dispute")
    selected = form.getlist("evidence")
    if any(category not in CATEGORIES for category in selected):
        raise HTTPException(422, "Unknown evidence category")
    evidence = {
        category: str(form.get(f"evidence_{category}", "")).strip() for category in selected
    }
    if decision == "fight" and (not letter or not evidence or not all(evidence.values())):
        raise HTTPException(
            422, "Challenges require a rebuttal letter and text for each evidence item"
        )
    confirmation = "PP-" + secrets.token_hex(4).upper()
    try:
        with request.app.state.store.connect() as connection:
            connection.execute(
                "INSERT INTO responses VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    dispute_id,
                    decision,
                    letter,
                    json.dumps(evidence),
                    confirmation,
                    "accepted" if decision == "accept" else "submitted",
                    datetime.now(UTC).isoformat(),
                ),
            )
    except sqlite3.IntegrityError:
        raise HTTPException(409, "A response was already recorded for this dispute") from None
    return RedirectResponse(f"/disputes/{dispute_id}/confirmation", status_code=303)


@router.get("/disputes/{dispute_id}/confirmation", dependencies=[Depends(require_login)])
def confirmation(request: Request, dispute_id: str) -> HTMLResponse:
    response = request.app.state.store.responses().get(dispute_id)
    if response is None:
        raise HTTPException(404, "No response has been recorded")
    return render(request, "confirmation", response=response)


@router.post("/admin/adjudicate", dependencies=[Depends(require_admin)])
def adjudicate(request: Request) -> dict[str, Any]:
    store, results = request.app.state.store, []
    with store.connect() as connection:
        for case in store.cases():
            dispute_id = case["dispute"]["dispute_id"]
            row = connection.execute(
                "SELECT * FROM responses WHERE dispute_id = ?", (dispute_id,)
            ).fetchone()
            if row is None or row["status"] != "submitted":
                continue
            outcome = "won" if issuer_wins(case, json.loads(row["evidence"])) else "lost"
            connection.execute(
                "UPDATE responses SET status = ? WHERE dispute_id = ?", (outcome, dispute_id)
            )
            results.append({"dispute_id": dispute_id, "outcome": outcome})
    return {"adjudicated": len(results), "results": results}
