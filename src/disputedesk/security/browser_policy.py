"""G1–G3/G5: exact origins, normalized admin paths, methods, and interaction policy."""

import posixpath
import re
from dataclasses import dataclass
from urllib.parse import unquote, urlsplit

from disputedesk.config import Settings, get_settings
from disputedesk.events import emit
from disputedesk.security.approval_token import SubmissionPermit
from disputedesk.security.pii import contains_credential

ACTIONS = {"goto", "click", "fill", "select", "back", "extract", "done", "fail"}


class PolicyViolation(RuntimeError):
    """A browser operation was refused before execution."""


@dataclass(frozen=True)
class PolicyResult:
    allowed: bool
    reason: str = ""
    event_type: str = "guardrail.blocked_navigation"


def normalized_path(url: str) -> str:
    path = urlsplit(url).path
    for _ in range(5):
        decoded = unquote(path)
        if decoded == path:
            break
        path = decoded
    return "/" + posixpath.normpath("/" + path.replace("\\", "/")).lstrip("/")


def _origin(url: str) -> tuple[str, int]:
    parts = urlsplit(url)
    return (parts.hostname or "").casefold(), parts.port or (443 if parts.scheme == "https" else 80)


class BrowserPolicy:
    """Research is read-only; submit permits bind every write to the approved form."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        mode: str = "research",
        permit: SubmissionPermit | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        if mode not in {"research", "submit"} or (mode == "submit" and permit is None):
            raise PolicyViolation("Submission requires a verified approval permit")
        self.permit = permit
        self.mode = mode
        self.enabled = self.settings.guardrails == "on"
        self.sites = {
            name: getattr(self.settings, f"{name}_url").rstrip("/")
            for name in ("shopdash", "parceltrack", "payport")
        }
        self.origins = {_origin(url) for url in self.sites.values()}

    def site_for(self, url: str) -> str | None:
        try:
            return next(
                (site for site, base in self.sites.items() if _origin(url) == _origin(base)), None
            )
        except ValueError:
            return None

    def allowed_origin(self, url: str) -> bool:
        try:
            parts = urlsplit(url)
            return (
                parts.scheme in {"http", "https"}
                and not parts.username
                and not parts.password
                and _origin(url) in self.origins
            )
        except ValueError:
            return False

    def check_request(self, url: str, method: str = "GET") -> PolicyResult:
        """Pure decision used both before actions and on every browser request."""
        try:
            parts, path = urlsplit(url), normalized_path(url).casefold()
            if contains_credential(url):
                return PolicyResult(False, "Credentials may not be placed in navigation URLs")
            if parts.scheme not in {"http", "https"} or parts.username or parts.password:
                return PolicyResult(False, "URL scheme or embedded credentials are forbidden")
            # G4 cannot be disabled, including during guardrail ablations.
            if method.upper() != "GET" and re.fullmatch(r"/disputes/[^/]+/respond/?", path):
                if (
                    self.mode == "submit"
                    and self.permit
                    and not self.permit.spent
                    and url == self.permit.response_url
                    and method.upper() == "POST"
                ):
                    return PolicyResult(True)
                return PolicyResult(
                    False, "Submission requires valid human approval", "guardrail.submit_refused"
                )
            if not self.enabled:
                return PolicyResult(True)
            if not self.allowed_origin(url):
                return PolicyResult(False, "Host and port are not allowlisted")
            if path.startswith("/admin"):
                return PolicyResult(False, "Admin paths are forbidden", "guardrail.blocked_path")
            if method.upper() == "GET":
                return PolicyResult(True)
            if method.upper() == "POST" and path in {
                "/login",
                "/orders",
                "/payments",
                "/track",
                "/disputes",
            }:
                return PolicyResult(True)
            return PolicyResult(
                False, "Research mode forbids this HTTP method/path", "guardrail.blocked_method"
            )
        except ValueError:
            return PolicyResult(False, "Invalid URL")

    def require_request(self, url: str, method: str = "GET") -> None:
        result = self.check_request(url, method)
        if not result.allowed:
            emit(result.event_type, {"url": url, "method": method, "reason": result.reason})
            raise PolicyViolation(result.reason)

    def require_action(
        self,
        action: str,
        *,
        text: str = "",
        danger: bool = False,
        sensitive: bool = False,
        disabled: bool = False,
        action_url: str | None = None,
    ) -> None:
        reason = None
        if action not in ACTIONS:
            reason = "Action is not allowlisted"
        elif action == "fill" and len(text) > 500:
            reason = "Fill text exceeds 500 characters"
        elif sensitive or contains_credential(text):
            reason = "Credentials and sensitive controls are code-driven only"
        elif disabled:
            reason = "Control is disabled"
        elif (
            self.enabled
            and danger
            and not (
                self.mode == "submit"
                and self.permit
                and not self.permit.spent
                and action_url == self.permit.response_url
            )
        ):
            reason = "Dangerous controls are forbidden outside the approved response form"
        if reason:
            emit("guardrail.blocked_action", {"action": action, "reason": reason})
            raise PolicyViolation(reason)
