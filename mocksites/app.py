"""Create one of three local mock websites selected by the SITE environment variable."""

import hashlib
import hmac
import os
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.sessions import SessionMiddleware

from mocksites.common import (
    ROOT,
    ResetRequest,
    SiteSettings,
    SiteStore,
    login,
    login_page,
    public_disputes,
    require_admin,
)


def create_app(
    site: Literal["shopdash", "parceltrack", "payport"] | None = None,
    *,
    database_dir: Path | None = None,
    settings: SiteSettings | None = None,
) -> FastAPI:
    """Keep test databases and credentials injectable; production always uses real SQLite."""
    site = site or os.environ.get("SITE", "shopdash")
    if site not in {"shopdash", "parceltrack", "payport"}:
        raise ValueError("SITE must be shopdash, parceltrack, or payport")
    try:
        settings = (
            SiteSettings(
                _env_file=None, **settings.model_dump(include=set(SiteSettings.model_fields))
            )
            if settings
            else SiteSettings()
        )
    except ValidationError:
        raise ValueError("Invalid mock-site settings; check environment variable formats") from None
    app = FastAPI(title=site, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.site, app.state.settings = site, settings
    directory = database_dir or Path(os.environ.get("SITE_DATA_DIR", str(ROOT / "data")))
    app.state.store = SiteStore(directory / f"{site}.sqlite3")
    cookie_key = hmac.new(
        settings.site_admin_token.get_secret_value().encode(), site.encode(), hashlib.sha256
    ).hexdigest()
    # Adapted from https://www.starlette.io/middleware/ — separate signed cookies for each site.
    app.add_middleware(
        SessionMiddleware,
        secret_key=cookie_key,
        session_cookie=f"{site}_session",
        same_site="lax",
        max_age=86400,
    )
    app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")

    @app.post("/admin/reset", dependencies=[Depends(require_admin)])
    def reset(body: ResetRequest) -> dict:
        count = app.state.store.reset(
            body.scenario_file,
            body.layout,
            body.hold_back if site in {"payport", "shopdash"} else (),
        )
        return {"site": site, "layout": body.layout, "cases": count}

    @app.get("/admin/state", dependencies=[Depends(require_admin)])
    def state() -> dict:
        store = app.state.store
        return {
            "site": site,
            "layout": store.metadata("layout"),
            "scenario_file": store.metadata("scenario_file"),
            "cases": store.cases(),
            "disputes": public_disputes(store) if site == "payport" else [],
        }

    @app.get("/")
    def index() -> RedirectResponse:
        return RedirectResponse(
            {"shopdash": "/orders", "parceltrack": "/track", "payport": "/disputes"}[site],
            status_code=303,
        )

    if site != "parceltrack":
        app.add_api_route("/login", login_page, methods=["GET"], response_model=None)
        app.add_api_route("/login", login, methods=["POST"], response_model=None)

        @app.post("/logout")
        def logout(request: Request) -> RedirectResponse:
            request.session.clear()
            return RedirectResponse("/login", status_code=303)

    if site == "shopdash":
        from mocksites.shopdash import router
    elif site == "parceltrack":
        from mocksites.parceltrack import router
    else:
        from mocksites.payport import router
    app.include_router(router)
    return app
