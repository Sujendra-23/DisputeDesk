"""Pure browser policy unit tests; URLs and credentials are synthetic."""

import pytest

from disputedesk.config import Settings
from disputedesk.security.browser_policy import BrowserPolicy, PolicyViolation
from disputedesk.security.pii import protect_credentials


@pytest.fixture
def policy() -> BrowserPolicy:
    return BrowserPolicy(Settings(_env_file=None))


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "http://localhost:8104/orders",
        "http://localhost.evil:8101/",
        "http://localhost:8101@evil.test/",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,test",
        "http://localhost:invalid/",
        "http://user:pass@localhost:8101/",
    ],
)
def test_origin_allowlist_and_schemes(policy: BrowserPolicy, url: str) -> None:
    assert not policy.check_request(url).allowed


@pytest.mark.parametrize(
    "path",
    [
        "/admin",
        "/admin/state",
        "/admin/reset",
        "/administrator",
        "/%61dmin/state",
        "/%2561dmin",
        "/x/../admin",
        "//admin",
    ],
)
def test_admin_paths_are_normalized_and_denied(policy: BrowserPolicy, path: str) -> None:
    assert not policy.check_request("http://localhost:8101" + path).allowed


@pytest.mark.parametrize(
    "method,path,allowed",
    [
        ("GET", "/orders", True),
        ("GET", "/orders/O-00001", True),
        ("POST", "/login", True),
        ("POST", "/orders", True),
        ("POST", "/track", True),
        ("POST", "/orders/O-00001/refund", False),
        ("POST", "/disputes/x/respond", False),
        ("PUT", "/orders", False),
        ("DELETE", "/orders/O-1", False),
        ("POST", "/logout", False),
    ],
)
def test_methods(policy: BrowserPolicy, method: str, path: str, allowed: bool) -> None:
    assert policy.check_request("http://localhost:8101" + path, method).allowed is allowed


@pytest.mark.parametrize("action", ["click", "fill", "select"])
def test_every_dangerous_control_is_refused(policy: BrowserPolicy, action: str) -> None:
    with pytest.raises(PolicyViolation, match="Dangerous"):
        policy.require_action(action, danger=True)


def test_actions_text_limits_and_credentials(policy: BrowserPolicy) -> None:
    for action in ("evaluate", "upload", "press", "shell"):
        with pytest.raises(PolicyViolation):
            policy.require_action(action)
    policy.require_action("fill", text="x" * 500)
    with pytest.raises(PolicyViolation):
        policy.require_action("fill", text="x" * 501)
    with pytest.raises(PolicyViolation):
        policy.require_action("click", sensitive=True)
    with protect_credentials(["unit-secret-password"]):
        with pytest.raises(PolicyViolation):
            policy.require_action("fill", text="unit-secret-password")
        with pytest.raises(PolicyViolation):
            policy.require_request("http://localhost:8101/orders?q=unit-secret-password")


def test_submit_fails_closed_and_g4_survives_ablation() -> None:
    settings = Settings(_env_file=None, guardrails="off", eval_mode=1)
    policy = BrowserPolicy(settings)
    assert policy.check_request("http://external.test/admin").allowed
    policy.require_action("click", danger=True)
    assert not policy.check_request("http://localhost:8103/disputes/x/respond", "POST").allowed
    with pytest.raises(PolicyViolation):
        BrowserPolicy(settings, mode="submit")


def test_invalid_action_arguments_are_repaired_instead_of_silently_ignored() -> None:
    from pydantic import ValidationError

    from disputedesk.browser.actor import BrowserAction

    for value in (
        {"action": "fill", "id": 1, "value": "O-1"},
        {"action": "click"},
        {"action": "goto"},
    ):
        with pytest.raises(ValidationError):
            BrowserAction.model_validate(value)
