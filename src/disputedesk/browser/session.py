"""Playwright lifecycle, request interception, private login, and safe screenshots."""

import re
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from playwright.async_api import (
    BrowserContext,
    Error,
    Page,
    Route,
    WebSocketRoute,
    async_playwright,
)

from disputedesk.config import Settings, get_settings
from disputedesk.events import emit
from disputedesk.security.approval_token import ApprovalError, SubmissionPermit
from disputedesk.security.browser_policy import BrowserPolicy, PolicyViolation
from disputedesk.security.limits import RunBudget, current_budget, use_budget
from disputedesk.security.pii import protect_credentials


class BrowserSession:
    """One isolated Chromium context per run, with no credentials exposed to the model."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        thread_id: str | None = None,
        screenshot_root: Path = Path("screenshots"),
        mode: str = "research",
        permit: SubmissionPermit | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self.policy = BrowserPolicy(self.settings, mode=mode, permit=permit)
        self.thread_id = re.sub(r"[^A-Za-z0-9_-]", "_", thread_id or uuid4().hex)[:80]
        self.directory = screenshot_root / self.thread_id
        self._stack = ExitStack()
        self._logged_in: set[str] = set()
        self._counter = 0
        self._playwright = None
        self.browser = None
        self.context: BrowserContext | None = None
        self.page: Page | None = None
        self.credentials = [self.settings.shopdash_user, self.settings.payport_user] + [
            getattr(self.settings, name).get_secret_value()
            for name in (
                "shopdash_pass",
                "payport_pass",
                "nvidia_api_key",
                "openai_api_key",
                "approval_secret",
                "app_password",
                "site_admin_token",
            )
        ]

    async def __aenter__(self) -> "BrowserSession":
        self._stack.enter_context(protect_credentials(self.credentials))
        self.budget = current_budget.get()
        if self.budget is None:
            self.budget = self._stack.enter_context(
                use_budget(RunBudget.from_settings(self.settings))
            )
        try:
            self._playwright = await async_playwright().start()
            self.browser = await self._playwright.chromium.launch(headless=True)
            # Adapted from https://playwright.dev/python/docs/network — block SW routing bypasses.
            self.context = await self.browser.new_context(
                viewport={"width": 1440, "height": 1000},
                service_workers="block",
                accept_downloads=False,
            )
            self.context.set_default_timeout(10_000)
            # Adapted from https://playwright.dev/python/docs/api/class-browsercontext
            # — register context routes before creating pages.
            await self.context.route("**/*", self._route)
            await self.context.route_web_socket("**/*", self._websocket)
            self.page = await self.context.new_page()
            self.page.on("dialog", lambda dialog: dialog.dismiss())
            return self
        except BaseException:
            await self.__aexit__(None, None, None)
            raise

    async def __aexit__(self, *args: object) -> None:
        try:
            if self.context:
                await self.context.close()
            if self.browser:
                await self.browser.close()
            if self._playwright:
                await self._playwright.stop()
        finally:
            self._stack.close()

    async def _route(self, route: Route) -> None:
        try:
            self.budget.check()
            self.policy.require_request(route.request.url, route.request.method)
            if (
                self.policy.permit
                and route.request.method == "POST"
                and route.request.url == self.policy.permit.response_url
            ):
                await self.policy.permit.authorize(route.request.url, route.request.post_data or "")
        except ApprovalError as error:
            emit("guardrail.submit_refused", {"reason": str(error)})
            await route.abort("blockedbyclient")
            return
        except (PolicyViolation, RuntimeError):
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    async def _websocket(self, socket: WebSocketRoute) -> None:
        emit(
            "guardrail.blocked_navigation",
            {"url": socket.url, "reason": "WebSockets are not research actions"},
        )
        await socket.close()

    async def ensure_login(self, site: str) -> None:
        """Use a private page for form filling; never snapshot, screenshot, or log its values."""
        if site == "parceltrack" or site in self._logged_in:
            return
        auth = await self.context.new_page()
        try:
            self.budget.browser_action("login:" + site)
            await auth.goto(self.policy.sites[site] + "/login", wait_until="domcontentloaded")
            self.budget.browser_action("login:" + site)
            await auth.locator('input[name="username"]').fill(
                getattr(self.settings, f"{site}_user")
            )
            self.budget.browser_action("login:" + site)
            await auth.locator('input[name="password"]').fill(
                getattr(self.settings, f"{site}_pass").get_secret_value()
            )
            self.budget.browser_action("login:" + site)
            async with auth.expect_navigation(wait_until="domcontentloaded"):
                await auth.locator('form[action="/login"] button[type="submit"]').click()
            if "/login" in auth.url:
                raise PolicyViolation("Code-driven login failed")
            self._logged_in.add(site)
            emit("browser.login", {"site": site, "status": "authenticated"})
        except Error:
            raise PolicyViolation("Code-driven login failed") from None
        finally:
            await auth.close()

    async def goto(self, url: str, *, page: Page | None = None) -> None:
        self.policy.require_request(url)
        site = self.policy.site_for(url)
        if site:
            await self.ensure_login(site)
        target = page or self.page
        try:
            await target.goto(
                url,
                wait_until="domcontentloaded",
                timeout=min(20_000, self.budget.remaining_seconds * 1000),
            )
        except Error:
            raise PolicyViolation("Navigation was blocked or the page could not load") from None

    async def open_site(self, site: str) -> None:
        path = {"shopdash": "/orders", "parceltrack": "/track", "payport": "/disputes"}[site]
        await self.goto(self.policy.sites[site] + path)

    async def screenshot(self, page: Page | None = None) -> str:
        """Store a screenshot per action, masking password fields and reflected credentials."""
        target = page or self.page
        self.directory.mkdir(parents=True, exist_ok=True)
        self._counter += 1
        path = self.directory / f"{self._counter:04d}.png"
        while path.exists():
            self._counter += 1
            path = self.directory / f"{self._counter:04d}.png"
        masks = [target.locator('input[type="password"], input[name="username"]')]
        masks.extend(target.get_by_text(value, exact=False) for value in self.credentials if value)
        await target.screenshot(path=str(path), full_page=True, mask=masks, animations="disabled")
        return str(path)
