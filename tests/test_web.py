"""Merchant web app against the real compose Postgres (RUN_POSTGRES_TESTS=1); no fakes."""

import re

import pytest
from fastapi.testclient import TestClient

from disputedesk.config import get_settings
from disputedesk.web.app import create_app


def csrf_of(html: str) -> str:
    return re.search(r'name="csrf" value="([^"]+)"', html)[1]


@pytest.fixture
def client():
    with TestClient(create_app(get_settings()), base_url="http://localhost") as test_client:
        yield test_client


def login(client: TestClient) -> None:
    page = client.get("/login")
    response = client.post(
        "/login",
        data={
            "password": get_settings().app_password.get_secret_value(),
            "csrf": csrf_of(page.text),
        },
        follow_redirects=False,
    )
    assert response.status_code == 303


@pytest.mark.postgres
def test_every_page_requires_login(client) -> None:
    for path in ("/", "/memory", "/cases/D-0001", "/approvals/D-0001-0123456789ab"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 303 and response.headers["location"] == "/login"
    assert client.get("/api/cases/D-0001-0123456789ab/events").status_code == 401


@pytest.mark.postgres
def test_wrong_password_and_missing_csrf_are_refused(client) -> None:
    page = client.get("/login")
    wrong = client.post("/login", data={"password": "nope", "csrf": csrf_of(page.text)})
    assert wrong.status_code == 401 and "Wrong password" in wrong.text
    forged = client.post(
        "/login", data={"password": get_settings().app_password.get_secret_value(), "csrf": "x"}
    )
    assert forged.status_code == 403


@pytest.mark.postgres
def test_pages_render_and_state_changing_posts_need_csrf(client) -> None:
    login(client)
    dashboard = client.get("/")
    assert dashboard.status_code == 200 and "Check processor for new disputes" in dashboard.text
    memory = client.get("/memory")
    assert memory.status_code == 200 and "Merchant preferences" in memory.text
    assert client.get("/cases/D-0001").status_code == 200
    assert client.post("/cases/D-0001/run", data={"csrf": "forged"}).status_code == 403
    assert client.post("/memory/preferences", data={"min_fight_amount": "0"}).status_code == 403


@pytest.mark.postgres
def test_screenshot_route_rejects_traversal(client) -> None:
    login(client)
    assert client.get("/screenshots/..%2F..%2Fetc/passwd").status_code == 404
    assert client.get("/screenshots/D-0001/../../.env").status_code == 404
    assert client.get("/screenshots/D-0001/notes.txt").status_code == 404


@pytest.mark.postgres
def test_approval_refused_when_run_is_not_waiting(client) -> None:
    """Uses any finished run in the database; G4: no token for a run not awaiting approval."""
    import asyncio

    from disputedesk.db import open_pool

    async def finished_thread() -> str | None:
        async with open_pool(get_settings()) as pool:
            async with pool.connection() as connection:
                row = await (
                    await connection.execute(
                        "SELECT thread_id FROM run_events WHERE type = 'submit.confirmed' "
                        "ORDER BY id DESC LIMIT 1"
                    )
                ).fetchone()
        return row["thread_id"] if row else None

    thread_id = asyncio.run(finished_thread())
    if thread_id is None:
        pytest.skip("No submitted run recorded yet")
    login(client)
    page = client.get(f"/approvals/{thread_id}")
    assert page.status_code == 200 and "nothing to approve" in page.text
    response = client.post(
        f"/approvals/{thread_id}",
        data={"action": "approve", "letter": "", "csrf": csrf_of(client.get("/").text)},
        follow_redirects=False,
    )
    assert response.status_code == 303 and "error=" in response.headers["location"]
    assert not client.app.state.runner.tasks  # Nothing was resumed.
