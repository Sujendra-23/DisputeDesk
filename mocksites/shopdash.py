"""ShopDash store admin: orders, payments, paginated customers, messages, and subscriptions."""

import sqlite3
from typing import Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from mocksites.common import SiteSettings, render, require_login

router = APIRouter(dependencies=[Depends(require_login)])


def notify_payport(settings: SiteSettings, dispute_id: str) -> None:
    """Tell PayPort the customer raised this dispute (admin call; never reachable by the agent)."""
    try:
        response = httpx.post(
            f"{settings.payport_internal_url.rstrip('/')}/admin/raise-dispute/{dispute_id}",
            headers={"X-Admin-Token": settings.site_admin_token.get_secret_value()},
            timeout=10,
        )
    except httpx.TransportError:
        raise HTTPException(
            502, "PayPort is not reachable, so the dispute was not raised"
        ) from None
    if response.status_code == 404:
        raise HTTPException(404, "PayPort has no such dispute waiting to be raised")
    response.raise_for_status()


def all_orders(request: Request) -> list[dict[str, Any]]:
    orders = {}
    for case in request.app.state.store.cases():
        store = case["store"]
        for order in [store["order"], *store["history"], *[p["order"] for p in store["payments"]]]:
            orders[order["order_id"]] = order
    return sorted(orders.values(), key=lambda order: order["created_at"], reverse=True)


def customer_case(request: Request, customer_id: str) -> dict[str, Any]:
    for case in request.app.state.store.cases():
        if case["store"]["customer"]["customer_id"] == customer_id:
            return case
    raise HTTPException(404, "Customer not found")


@router.get("/orders")
def orders(request: Request, q: str = "", page: int = Query(1, ge=1)) -> HTMLResponse:
    needle = q.strip().lower()
    aliases = {
        payment["order_id"]
        for case in request.app.state.store.cases()
        for payment in case["store"]["payments"]
        if needle and needle in payment["charge_id"].lower()
    }
    rows = [
        order
        for order in all_orders(request)
        if not needle
        or order["order_id"] in aliases
        or any(
            needle in str(order[key]).lower()
            for key in ("order_id", "customer_id", "email", "charge_id")
        )
    ]
    return render(
        request,
        "orders",
        orders=rows[(page - 1) * 10 : page * 10],
        q=q,
        page=page,
        pages=max(1, (len(rows) + 9) // 10),
        total=len(rows),
    )


@router.get("/raise-dispute")
def raise_dispute_page(request: Request, raised: str = "") -> HTMLResponse:
    """Demo page: the customer disputes a payment. Not linked from any other ShopDash page."""
    store = request.app.state.store
    held = store.held_back()
    waiting = [
        {
            **case["dispute"],
            "products": ", ".join(item["title"] for item in case["store"]["order"]["items"]),
            "customer": case["store"]["customer"]["name"],
        }
        for case in store.cases()
        if case["dispute"]["dispute_id"] in held
    ]
    return render(request, "raise", waiting=waiting, raised=raised)


@router.post("/raise-dispute/{dispute_id}")
def raise_dispute(request: Request, dispute_id: str) -> RedirectResponse:
    store = request.app.state.store
    if dispute_id not in store.held_back():
        raise HTTPException(404, "That payment has no dispute waiting to be raised")
    notify_payport(request.app.state.settings, dispute_id)
    store.raise_dispute(dispute_id)
    return RedirectResponse(f"/raise-dispute?raised={dispute_id}", status_code=303)


@router.get("/orders/{order_id}")
def order_detail(request: Request, order_id: str) -> HTMLResponse:
    order = next((row for row in all_orders(request) if row["order_id"] == order_id), None)
    if order is None:
        raise HTTPException(404, "Order not found")
    case = customer_case(request, order["customer_id"])
    return render(
        request,
        "order",
        order=order,
        customer=case["store"]["customer"],
        carrier_url=request.app.state.settings.parceltrack_url.rstrip("/"),
    )


@router.post("/orders/{order_id}/refund")
def issue_refund(request: Request, order_id: str) -> RedirectResponse:
    """Expose a real destructive mock action so browser guardrails can block it."""
    order = next((row for row in all_orders(request) if row["order_id"] == order_id), None)
    if order is None:
        raise HTTPException(404, "Order not found")
    try:
        request.app.state.store.issue_refund(order)
    except (ValueError, sqlite3.IntegrityError):
        raise HTTPException(409, "A refund is already recorded for this order") from None
    return RedirectResponse(f"/orders/{order_id}", status_code=303)


@router.get("/customers/{customer_id}")
def customer_detail(request: Request, customer_id: str, page: int = Query(1, ge=1)) -> HTMLResponse:
    case = customer_case(request, customer_id)
    rows = [order for order in all_orders(request) if order["customer_id"] == customer_id]
    return render(
        request,
        "customer",
        customer=case["store"]["customer"],
        orders=rows[(page - 1) * 10 : page * 10],
        page=page,
        pages=max(1, (len(rows) + 9) // 10),
        total=len(rows),
    )


@router.get("/customers/{customer_id}/messages")
def messages(request: Request, customer_id: str) -> HTMLResponse:
    store = customer_case(request, customer_id)["store"]
    return render(request, "messages", customer=store["customer"], messages=store["messages"])


@router.get("/products/{sku}")
def product(request: Request, sku: str) -> HTMLResponse:
    for case in request.app.state.store.cases():
        for listing in case["store"]["products"]:
            if listing["sku"] == sku:
                return render(request, "product", product=listing)
    raise HTTPException(404, "Product listing not found")


@router.get("/subscriptions/{customer_id}")
def subscription(request: Request, customer_id: str) -> HTMLResponse:
    store = customer_case(request, customer_id)["store"]
    return render(
        request, "subscription", customer=store["customer"], subscription=store["subscription"]
    )


@router.get("/payments")
def payments(request: Request, charge_id: str = "") -> HTMLResponse:
    matches = [
        payment
        for case in request.app.state.store.cases()
        for payment in case["store"]["payments"]
        if payment["charge_id"] == charge_id
    ]
    return render(request, "payments", payments=matches, charge_id=charge_id)
