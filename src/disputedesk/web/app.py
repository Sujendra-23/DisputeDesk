"""FastAPI merchant app: login, CSRF, and a background runner for agent attempts.

Each attempt runs as an asyncio task; all agent state lives in the Postgres
LangGraph checkpointer, so a case waiting for approval survives an app restart
and resumes from /approvals/{thread_id}. G11: new runs pass a token bucket.
"""

import asyncio
import hashlib
import hmac
import secrets
from collections.abc import AsyncIterator, Coroutine
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from psycopg.types.json import Jsonb
from starlette.middleware.sessions import SessionMiddleware

from disputedesk.agent.graph import new_thread_id, run_case
from disputedesk.config import Settings, get_settings
from disputedesk.db import init_db, open_pool
from disputedesk.security.limits import RunRateLimiter

HERE = Path(__file__).parent
templates = Jinja2Templates(directory=HERE / "templates")


class LoginRequired(Exception):
    """Raised by require_login; handled by redirecting to /login."""


def require_login(request: Request) -> None:
    if not request.session.get("merchant"):
        raise LoginRequired


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(24)
    return token


def check_csrf(request: Request, token: str) -> None:
    if not hmac.compare_digest(token or "", request.session.get("csrf", "")):
        raise HTTPException(403, "Form expired; reload the page and try again")


def render(request: Request, name: str, **context: Any) -> Response:
    return templates.TemplateResponse(
        request, name, {"csrf": csrf_token(request), "merchant": True, **context}
    )


class Runner:
    """Starts and resumes graph runs in the background; one task per checkpoint thread."""

    def __init__(self, app: FastAPI, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self.limiter = RunRateLimiter(settings.runs_per_minute)
        self.tasks: dict[str, asyncio.Task] = {}

    def running(self, thread_id: str) -> bool:
        task = self.tasks.get(thread_id)
        return task is not None and not task.done()

    def start(self, dispute_id: str) -> str:
        if not self.limiter.allow():
            raise HTTPException(429, "Run limit reached; wait a minute and try again")
        thread_id = new_thread_id(dispute_id)
        self._launch(
            thread_id,
            run_case(dispute_id, start_thread_id=thread_id, settings=self.settings),
        )
        return thread_id

    def resume(self, thread_id: str, *, reject: bool, edited_letter: str | None) -> None:
        if self.running(thread_id):
            raise HTTPException(409, "This run is already in progress")
        self._launch(
            thread_id,
            run_case(
                thread_id=thread_id,
                reject=reject,
                edited_letter=edited_letter,
                settings=self.settings,
            ),
        )

    def _launch(self, thread_id: str, work: Coroutine) -> None:
        async def guarded() -> None:
            try:
                await work
            except Exception as error:  # Shown on the case page; no raw exception text.
                async with self.app.state.pool.connection() as connection:
                    await connection.execute(
                        "INSERT INTO run_events(thread_id, type, payload) VALUES (%s, %s, %s)",
                        (thread_id, "run.failed", Jsonb({"reason": type(error).__name__})),
                    )

        self.tasks[thread_id] = asyncio.create_task(guarded())


def session_secret(settings: Settings) -> str:
    """Session-cookie key derived from (but distinct from) the approval HMAC secret."""
    secret = settings.approval_secret.get_secret_value().encode()
    return hashlib.sha256(b"disputedesk-session|" + secret).hexdigest()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_db(settings)
        async with open_pool(settings) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="DisputeDesk", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.state.runner = Runner(app, settings)
    app.add_middleware(
        SessionMiddleware,
        secret_key=session_secret(settings),
        same_site="strict",
        max_age=12 * 3600,
    )
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.exception_handler(LoginRequired)
    async def to_login(request: Request, exc: LoginRequired) -> Response:
        if request.url.path.startswith("/api/"):
            return Response(status_code=401)
        return RedirectResponse("/login", status_code=303)

    @app.get("/login")
    async def login_page(request: Request) -> Response:
        return templates.TemplateResponse(
            request, "login.html", {"csrf": csrf_token(request), "error": None}
        )

    @app.post("/login")
    async def login(request: Request, password: str = Form(""), csrf: str = Form("")) -> Response:
        check_csrf(request, csrf)
        expected = settings.app_password.get_secret_value()
        if not hmac.compare_digest(password.encode(), expected.encode()):
            return templates.TemplateResponse(
                request,
                "login.html",
                {"csrf": csrf_token(request), "error": "Wrong password"},
                status_code=401,
            )
        request.session.clear()
        request.session["merchant"] = True
        return RedirectResponse("/", status_code=303)

    @app.post("/logout")
    async def logout(request: Request) -> Response:
        request.session.clear()
        return RedirectResponse("/login", status_code=303)

    from disputedesk.web import routes_approval, routes_cases, routes_memory

    app.include_router(routes_cases.router)
    app.include_router(routes_approval.router)
    app.include_router(routes_memory.router)
    return app
