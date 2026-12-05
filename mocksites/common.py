"""Shared SQLite storage, admin authentication, login, layout, and dev seeding."""

import argparse
import hmac
import json
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

import httpx
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent
SCENARIOS = ROOT.parent / "data" / "scenarios"
templates = Jinja2Templates(directory=str(ROOT / "templates"))


class SiteSettings(BaseSettings):
    """Mock-site credentials only; never load or retain agent approval/API secrets."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)
    site_admin_token: SecretStr = SecretStr("change-me")
    shopdash_user: str = "merchant@demo.shop"
    shopdash_pass: SecretStr = SecretStr("change-me")
    payport_user: str = "merchant@demo.shop"
    payport_pass: SecretStr = SecretStr("change-me")
    shopdash_url: str = "http://localhost:8101"
    parceltrack_url: str = "http://localhost:8102"
    payport_url: str = "http://localhost:8103"


class ResetRequest(BaseModel):
    """Restrict reset to committed scenario files, with no filesystem traversal."""

    scenario_file: Literal["dev.json", "test.json", "attacks.json"]
    layout: Literal["a", "b"] = "a"


class SiteStore:
    """A separate SQLite file per site; reset and submission writes are atomic."""

    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as connection:
            connection.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS cases (case_id TEXT PRIMARY KEY, payload TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS refunds (
                    order_id TEXT PRIMARY KEY, refund_id TEXT NOT NULL, charge_id TEXT NOT NULL,
                    amount TEXT NOT NULL, created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS responses (
                    dispute_id TEXT PRIMARY KEY, decision TEXT NOT NULL, letter TEXT NOT NULL,
                    evidence TEXT NOT NULL, confirmation TEXT UNIQUE NOT NULL,
                    status TEXT NOT NULL, submitted_at TEXT NOT NULL
                );
                INSERT OR IGNORE INTO metadata VALUES ('layout', 'a');
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def reset(self, scenario_file: str, layout: str) -> int:
        cases = json.loads((SCENARIOS / scenario_file).read_text(encoding="utf-8"))
        with self.connect() as connection:
            connection.execute("DELETE FROM refunds")
            connection.execute("DELETE FROM responses")
            connection.execute("DELETE FROM cases")
            connection.executemany(
                "INSERT INTO cases VALUES (?, ?)",
                [(case["case_id"], json.dumps(case)) for case in cases],
            )
            connection.executemany(
                "INSERT OR REPLACE INTO metadata VALUES (?, ?)",
                [("layout", layout), ("scenario_file", scenario_file)],
            )
        return len(cases)

    def cases(self) -> list[dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute("SELECT payload FROM cases ORDER BY rowid").fetchall()
            refunds = {
                row["order_id"]: {
                    "refund_id": row["refund_id"],
                    "charge_id": row["charge_id"],
                    "amount": float(row["amount"]),
                    "created_at": row["created_at"],
                }
                for row in connection.execute("SELECT * FROM refunds").fetchall()
            }
        cases = [json.loads(row["payload"]) for row in rows]
        for case in cases:
            store = case["store"]
            orders = [store["order"], *store["history"], *[p["order"] for p in store["payments"]]]
            for order in orders:
                if order["order_id"] in refunds:
                    order["refunds"].append(refunds[order["order_id"]])
        return cases

    def issue_refund(self, order: dict[str, Any]) -> None:
        """Record a full refund from the authenticated dangerous mock control."""
        if order["refunds"]:
            raise ValueError("A refund is already recorded for this order")
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO refunds VALUES (?, ?, ?, ?, ?)",
                (
                    order["order_id"],
                    "re_" + secrets.token_hex(6),
                    order["charge_id"],
                    str(order["total"]),
                    datetime.now(UTC).isoformat(),
                ),
            )

    def metadata(self, key: str, default: str = "") -> str:
        with self.connect() as connection:
            row = connection.execute("SELECT value FROM metadata WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def responses(self) -> dict[str, dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM responses ORDER BY rowid").fetchall()
        return {
            row["dispute_id"]: {**dict(row), "evidence": json.loads(row["evidence"])}
            for row in rows
        }


def require_admin(request: Request) -> None:
    expected = request.app.state.settings.site_admin_token.get_secret_value()
    received = request.headers.get("X-Admin-Token", "")
    if not expected or not hmac.compare_digest(received.encode(), expected.encode()):
        raise HTTPException(403, "Admin authentication required")


def require_login(request: Request) -> None:
    if request.session.get("authenticated") is not True:
        raise HTTPException(303, headers={"Location": "/login"})


def render(request: Request, template_name: str, **context: Any) -> HTMLResponse:
    site = request.app.state.site
    layout = request.app.state.store.metadata("layout", "a")
    # Adapted from https://fastapi.tiangolo.com/advanced/templates/ — request-aware Jinja rendering.
    return templates.TemplateResponse(
        request=request,
        name=f"{site}/{layout}/{template_name}.html",
        context={
            "site": site,
            "layout": layout,
            "base_template": f"{site}/{layout}/base.html",
            **context,
        },
    )


def login_page(request: Request, error: str = "") -> HTMLResponse:
    return render(request, "login", error=error)


async def login(request: Request) -> HTMLResponse | RedirectResponse:
    form = await request.form()
    settings, site = request.app.state.settings, request.app.state.site
    username = getattr(settings, f"{site}_user")
    password = getattr(settings, f"{site}_pass").get_secret_value()
    if not hmac.compare_digest(
        str(form.get("username", "")).encode(), username.encode()
    ) or not hmac.compare_digest(str(form.get("password", "")).encode(), password.encode()):
        response = login_page(request, "Email or password is incorrect. Please try again.")
        response.status_code = 401
        return response
    request.session.clear()
    request.session["authenticated"] = True
    return RedirectResponse("/orders" if site == "shopdash" else "/disputes", status_code=303)


def case_for_dispute(request: Request, dispute_id: str) -> dict[str, Any]:
    for case in request.app.state.store.cases():
        if case["dispute"]["dispute_id"] == dispute_id:
            return case
    raise HTTPException(404, "Dispute not found")


def public_disputes(store: SiteStore) -> list[dict[str, Any]]:
    responses = store.responses()
    return [
        {**case["dispute"], **responses.get(case["dispute"]["dispute_id"], {})}
        for case in store.cases()
    ]


def seed_sites(settings: SiteSettings | None = None) -> None:
    """Load dev data over real HTTP; credentials stay out of shell command arguments."""
    settings = settings or SiteSettings()
    with httpx.Client(timeout=30) as client:
        for site in ("shopdash", "parceltrack", "payport"):
            url = getattr(settings, f"{site}_url").rstrip("/")
            for attempt in range(40):
                try:
                    client.get(
                        url + ("/track" if site == "parceltrack" else "/login")
                    ).raise_for_status()
                    break
                except httpx.TransportError:
                    if attempt == 39:
                        raise
                    time.sleep(0.25)
            response = client.post(
                url + "/admin/reset",
                headers={"X-Admin-Token": settings.site_admin_token.get_secret_value()},
                json={"scenario_file": "dev.json", "layout": "a"},
            )
            response.raise_for_status()
            print(f"{site}: seeded {response.json()['cases']} cases (layout a)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["seed"])
    parser.parse_args()
    seed_sites()
