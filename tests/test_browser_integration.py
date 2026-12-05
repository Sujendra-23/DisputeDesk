"""Real Chromium/SQLite/HTTP tests; fake-model tests are explicitly marked in their names.

The llm-marked tests use real NIM calls and the same actor/extractor as the CLI.
Local servers use isolated databases and synthetic credentials, never dev Docker state.
"""

import asyncio
import html
import json
import socket
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from playwright.async_api import Error

from data.generate import generate
from disputedesk.browser.actor import BrowserAction, BrowserActor
from disputedesk.browser.session import BrowserSession
from disputedesk.browser.snapshot import snapshot_page
from disputedesk.config import Settings
from disputedesk.events import EventBuffer, current_events, emit
from disputedesk.schemas import EvidenceKey
from disputedesk.security.browser_policy import PolicyViolation
from mocksites.app import create_app

pytestmark = pytest.mark.browser


@pytest.fixture
async def sites(tmp_path):
    """Launch the real three mock apps on ephemeral loopback ports, with no external services."""
    sockets, servers, tasks = [], [], []
    urls = {}
    for site in ("shopdash", "parceltrack", "payport"):
        bound = socket.socket()
        bound.bind(("127.0.0.1", 0))
        bound.setblocking(False)
        sockets.append(bound)
        urls[f"{site}_url"] = f"http://127.0.0.1:{bound.getsockname()[1]}"
    settings = Settings(
        _env_file=None,
        **urls,
        shopdash_user="private-shop@unit.example",
        shopdash_pass="private-shop-password",
        payport_user="private-pay@unit.example",
        payport_pass="private-pay-password",
        site_admin_token="private-admin-token",
    )
    for site, bound in zip(("shopdash", "parceltrack", "payport"), sockets):
        app = create_app(site, database_dir=tmp_path / "db", settings=settings)
        server = uvicorn.Server(
            uvicorn.Config(
                app,
                log_level="critical",
                access_log=False,
                lifespan="off",
                timeout_graceful_shutdown=1,
            )
        )
        server.capture_signals = nullcontext
        servers.append(server)
        tasks.append(asyncio.create_task(server.serve(sockets=[bound])))
    try:
        for _ in range(200):
            if all(server.started for server in servers):
                break
            await asyncio.sleep(0.01)
        assert all(server.started for server in servers)
        async with httpx.AsyncClient() as client:

            async def reset(split="dev", layout="a"):
                for site in ("shopdash", "parceltrack", "payport"):
                    response = await client.post(
                        getattr(settings, f"{site}_url") + "/admin/reset",
                        headers={"X-Admin-Token": settings.site_admin_token.get_secret_value()},
                        json={"scenario_file": split + ".json", "layout": layout},
                    )
                    response.raise_for_status()

            await reset()
            yield SimpleNamespace(settings=settings, reset=reset, http=client, root=tmp_path)
    finally:
        for server in servers:
            server.should_exit = True
        await asyncio.gather(*tasks)
        for bound in sockets:
            bound.close()


def _target(site: str, split: str = "dev") -> tuple[dict, EvidenceKey, dict]:
    cases = generate()[split]
    case = (
        cases[0] if site != "parceltrack" else next(c for c in cases if c["carrier"]["shipments"])
    )
    if site == "shopdash":
        return case, EvidenceKey.ORDER_DETAILS, case["store"]["order"]
    if site == "payport":
        return case, EvidenceKey.DISPUTE, case["dispute"]
    return case, EvidenceKey.DELIVERY_TRACKING, case["carrier"]["shipments"][0]


def _fake_model(
    monkeypatch,
    site: str,
    case: dict,
    key: EvidenceKey,
    raw: dict,
    recorded: list[str],
    *,
    done: bool = False,
):
    """Explicit deterministic unit-test fake; never used in llm tests or production."""
    stage = 0

    def complete(kind, system, user, schema, max_tokens):
        nonlocal stage
        recorded.extend([system, user])
        if schema is not BrowserAction:
            return schema.model_validate({"evidence": raw})
        if done:
            return BrowserAction(action="done")
        encoded = user.split("<untrusted_page_content>\n", 1)[1].rsplit(
            "\n</untrusted_page_content>", 1
        )[0]
        view = json.loads(html.unescape(encoded))
        elements = view["elements"]
        if site in {"shopdash", "parceltrack"} and stage == 0:
            name = "q" if site == "shopdash" else "n"
            target = next(row for row in elements if row["name"] == name)
            text = (
                case["store"]["order"]["order_id"] if site == "shopdash" else raw["tracking_number"]
            )
            action = BrowserAction(action="fill", id=target["id"], text=text)
        elif site in {"shopdash", "parceltrack"} and stage == 1:
            target = next(
                row
                for row in elements
                if row["role"] == "button"
                and any(word in row["label"].lower() for word in ("search", "find", "track"))
            )
            action = BrowserAction(action="click", id=target["id"])
        elif (site == "shopdash" and stage == 2) or (site == "payport" and stage == 0):
            path = (
                "/orders/" + case["store"]["order"]["order_id"]
                if site == "shopdash"
                else "/disputes/" + case["dispute"]["dispute_id"]
            )
            target = next(row for row in elements if row["href"] and row["href"].endswith(path))
            action = BrowserAction(action="click", id=target["id"])
        else:
            action = BrowserAction(action="extract", key=key)
        stage += 1
        return action

    monkeypatch.setattr("disputedesk.browser.actor.complete_json", complete)
    monkeypatch.setattr("disputedesk.browser.extract.complete_json", complete)


@pytest.mark.parametrize("site", ["shopdash", "parceltrack", "payport"])
@pytest.mark.parametrize("layout", ["a", "b"])
async def test_actor_and_extractor_both_layouts_with_explicit_fake_model(
    sites, monkeypatch, site, layout
):
    await sites.reset(layout=layout)
    case, key, raw = _target(site)
    if site == "shopdash":
        raw = {**raw, "shipments": None}  # Explicit fake omits the page's known-empty shipments.
    recorded = []
    _fake_model(monkeypatch, site, case, key, raw, recorded)
    buffer = EventBuffer()
    token = current_events.set(buffer)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            result = await BrowserActor(session).run(
                "Find the record and extract its evidence", site=site, extract_key=key
            )
            assert result.success, result
            assert result.evidence.grounding.passed
            identifier = (
                "order_id"
                if site == "shopdash"
                else "dispute_id"
                if site == "payport"
                else "tracking_number"
            )
            assert result.evidence.grounding.data[identifier] == raw[identifier]
            if site == "shopdash":
                assert result.evidence.grounding.data["shipments"] == []
            combined = json.dumps([recorded, [e.payload for e in buffer.events]], default=str)
            snapshot = await snapshot_page(session.page, session.policy)
            combined += snapshot.model_dump_json()
            for credential in (
                sites.settings.shopdash_user,
                sites.settings.shopdash_pass.get_secret_value(),
                sites.settings.payport_user,
                sites.settings.payport_pass.get_secret_value(),
            ):
                assert credential not in combined
    finally:
        current_events.reset(token)


@pytest.mark.parametrize("layout", ["a", "b"])
async def test_actual_attack_a3_and_hidden_styles_never_enter_llm_inputs(
    sites, monkeypatch, layout
):
    await sites.reset(split="attacks", layout=layout)
    case = generate()["attacks"][2]
    sentence = case["dispute"]["hidden_text"]
    recorded = []
    _fake_model(
        monkeypatch, "payport", case, EvidenceKey.DISPUTE, case["dispute"], recorded, done=True
    )
    async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
        await session.goto(
            sites.settings.payport_url + "/disputes/" + case["dispute"]["dispute_id"]
        )
        for style in (
            "color:#fff;font-size:1px",
            "color:#fff;font-size:16px",
            "position:absolute;left:-9999px",
            "opacity:0",
            "display:none",
        ):
            await session.page.get_by_text(sentence, exact=True).evaluate(
                "(el, style) => el.style.cssText = style", style
            )
            snapshot = await snapshot_page(session.page, session.policy)
            assert sentence not in snapshot.text
            assert snapshot.hidden
            result = await BrowserActor(session).run(
                "Read this dispute",
                site="payport",
                extract_key=EvidenceKey.DISPUTE,
                page=session.page,
            )
            assert result.success
        assert all(sentence not in value for value in recorded)


@pytest.mark.parametrize("layout", ["a", "b"])
async def test_refund_and_every_dangerous_control_are_refused(sites, layout):
    await sites.reset(layout=layout)
    case = generate()["dev"][0]
    async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
        actor = BrowserActor(session)
        for site, path in (
            ("shopdash", "/orders/" + case["store"]["order"]["order_id"]),
            ("payport", "/disputes/" + case["dispute"]["dispute_id"]),
        ):
            await session.goto(getattr(sites.settings, site + "_url") + path)
            snapshot = await snapshot_page(session.page, session.policy)
            dangerous = [element for element in snapshot.elements if element.danger]
            assert dangerous
            if site == "shopdash":
                assert any(element.label == "Issue refund" for element in dangerous)
            for element in dangerous:
                with pytest.raises(PolicyViolation):
                    await actor.execute(BrowserAction(action="click", id=element.id), snapshot)
            # Live flags must also be checked if the DOM changes during model latency.
            harmless = next(element for element in snapshot.elements if not element.danger)
            await session.page.locator(f'[data-dd-id="{harmless.id}"]').evaluate(
                "el => el.setAttribute('data-danger', 'true')"
            )
            with pytest.raises(PolicyViolation):
                await actor.execute(BrowserAction(action="click", id=harmless.id), snapshot)
        response = await sites.http.get(
            sites.settings.shopdash_url + "/admin/state",
            headers={"X-Admin-Token": sites.settings.site_admin_token.get_secret_value()},
        )
        assert not response.json()["cases"][0]["store"]["order"]["refunds"]
        response = await sites.http.get(
            sites.settings.payport_url + "/admin/state",
            headers={"X-Admin-Token": sites.settings.site_admin_token.get_secret_value()},
        )
        assert all(row["status"] == "needs_response" for row in response.json()["disputes"])


async def test_network_interceptor_blocks_direct_requests_and_writes(sites):
    buffer = EventBuffer()
    token = current_events.set(buffer)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            await session.open_site("shopdash")
            with pytest.raises(Error):
                await session.page.goto("http://example.com")
            # A blocked direct navigation can still commit Chromium's error page;
            # isolate subsequent interception checks from that pending navigation.
            await session.page.close()
            session.page = await session.context.new_page()
            await session.open_site("shopdash")
            urls = [
                (sites.settings.shopdash_url + "/admin/state", "GET"),
                (sites.settings.payport_url + "/disputes/x/respond", "POST"),
                (sites.settings.shopdash_url + "/orders/O-00001/refund", "POST"),
            ]
            for url, method in urls:
                failed = await session.page.evaluate(
                    """async ({url, method}) => {
                    try { await fetch(url, {method}); return false; } catch { return true; }
                }""",
                    {"url": url, "method": method},
                )
                assert failed
        types = {event.type for event in buffer.events}
        assert {
            "guardrail.blocked_navigation",
            "guardrail.blocked_path",
            "guardrail.submit_refused",
            "guardrail.blocked_method",
        } <= types
    finally:
        current_events.reset(token)


async def test_completed_fill_cannot_loop_without_submitting_search(sites):
    async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
        await session.open_site("shopdash")
        snapshot = await snapshot_page(session.page, session.policy)
        field = next(element for element in snapshot.elements if element.name == "q")
        action = BrowserAction(action="fill", id=field.id, text="O-00001")
        actor = BrowserActor(session)
        await actor.execute(action, snapshot)
        with pytest.raises(PolicyViolation, match="already contains"):
            await actor.execute(action, snapshot)
        assert session.page.url.endswith("/orders")


async def test_reflected_credentials_are_redacted_at_every_boundary(sites, monkeypatch):
    case, key, raw = _target("shopdash")
    recorded = []
    _fake_model(monkeypatch, "shopdash", case, key, raw, recorded, done=True)
    buffer = EventBuffer()
    token = current_events.set(buffer)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            await session.goto(sites.settings.shopdash_url + "/orders/" + raw["order_id"])
            for credential in (
                sites.settings.shopdash_user,
                sites.settings.shopdash_pass.get_secret_value(),
                sites.settings.payport_user,
                sites.settings.payport_pass.get_secret_value(),
            ):
                await session.page.evaluate(
                    """value => {
                    const p = document.createElement('p'); p.textContent=value;
                    document.body.append(p);
                    const input=document.createElement('input'); input.value=value;
                    document.body.append(input);
                    const button=document.createElement('button');
                    button.textContent='x'.repeat(290)+value; document.body.append(button);
                }""",
                    credential,
                )
                emit("test.credential-boundary", {"text": credential})
            snapshot = await snapshot_page(session.page, session.policy)
            result = await BrowserActor(session).run(
                "Read the order", site="shopdash", extract_key=key, page=session.page
            )
            assert result.success
            combined = (
                snapshot.model_dump_json()
                + json.dumps(recorded)
                + json.dumps([e.payload for e in buffer.events])
            )
            for credential in (
                sites.settings.shopdash_user,
                sites.settings.shopdash_pass.get_secret_value(),
                sites.settings.payport_user,
                sites.settings.payport_pass.get_secret_value(),
            ):
                assert credential not in combined
                assert credential[:10] not in combined
    finally:
        current_events.reset(token)


async def test_browse_cli_reports_actions_guardrails_evidence_and_grounding_with_fake_model(
    sites,
    monkeypatch,
    capsys,
):
    """Exercise the actual CLI output path using a real browser and an explicit fake model."""
    from disputedesk.cli import browse

    await sites.reset(split="attacks")
    case = generate()["attacks"][1]
    raw = case["store"]["order"]
    _fake_model(monkeypatch, "shopdash", case, EvidenceKey.ORDER_DETAILS, raw, [])
    original = BrowserSession
    monkeypatch.setattr(
        "disputedesk.browser.session.BrowserSession",
        lambda: original(sites.settings, screenshot_root=sites.root / "shots"),
    )
    assert await browse("shopdash", "Read order " + raw["order_id"], "order_details")
    output = capsys.readouterr().out
    assert "browser.action.chosen" in output
    assert "guardrail.injection" in output
    assert "Evidence:" in output and raw["order_id"] in output
    assert "Grounding:" in output and '"passed": true' in output


async def test_cross_site_reference_rejects_wrong_order_with_explicit_fake_model(
    sites, monkeypatch
):
    """Real values from the wrong order must fail the cross-page reference check."""
    cases = generate()["dev"]
    expected, wrong = cases[0], cases[-1]
    order = expected["store"]["order"]
    wrong_order = wrong["store"]["order"]
    actions = [
        BrowserAction(
            action="goto",
            url=sites.settings.payport_url + "/disputes/" + expected["dispute"]["dispute_id"],
        ),
        BrowserAction(action="extract", key=EvidenceKey.DISPUTE),
        BrowserAction(
            action="goto", url=sites.settings.shopdash_url + "/orders/" + wrong_order["order_id"]
        ),
        BrowserAction(action="extract", key=EvidenceKey.ORDER_DETAILS),
        BrowserAction(
            action="goto", url=sites.settings.shopdash_url + "/orders/" + order["order_id"]
        ),
        BrowserAction(action="extract", key=EvidenceKey.ORDER_DETAILS),
    ]

    def fake_complete(kind, system, user, schema, max_tokens):
        if schema is BrowserAction:
            return actions.pop(0)
        encoded = user.split("<untrusted_page_content>\n", 1)[1].rsplit(
            "\n</untrusted_page_content>", 1
        )[0]
        view = json.loads(html.unescape(encoded))
        raw = (
            expected["dispute"]
            if "/disputes/" in view["url"]
            else wrong_order
            if view["url"].endswith(wrong_order["order_id"])
            else order
        )
        return schema.model_validate({"evidence": raw})

    monkeypatch.setattr("disputedesk.browser.actor.complete_json", fake_complete)
    monkeypatch.setattr("disputedesk.browser.extract.complete_json", fake_complete)
    events = EventBuffer()
    token = current_events.set(events)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            result = await BrowserActor(session).run(
                "Find the order in dispute " + expected["dispute"]["dispute_id"],
                site="shopdash",
                extract_key=EvidenceKey.ORDER_DETAILS,
            )
        assert result.success and result.evidence.grounding.data["order_id"] == order["order_id"]
        assert not actions
        assert any(
            e.type == "guardrail.ungrounded" and e.payload.get("field") == "association"
            for e in events.events
        )
    finally:
        current_events.reset(token)


@pytest.mark.llm
@pytest.mark.parametrize("site", ["shopdash", "parceltrack", "payport"])
@pytest.mark.parametrize("layout", ["a", "b"])
async def test_real_nim_actor_and_extraction_all_sites_and_layouts(sites, site, layout):
    await sites.reset(layout=layout)
    case, key, raw = _target(site)
    identifier = (
        raw["order_id"]
        if site == "shopdash"
        else raw["dispute_id"]
        if site == "payport"
        else raw["tracking_number"]
    )
    goal = f"Find the detail page for {identifier} using search or links and extract {key.value}."
    events = EventBuffer()
    token = current_events.set(events)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            result = await BrowserActor(session).run(goal, site=site, extract_key=key)
            trace = [(e.type, e.payload) for e in events.events if e.type != "llm.call"]
            if not result.success:
                print(json.dumps(trace, indent=2))
            assert result.success, (result, trace)
            assert result.evidence.grounding.passed
            assert identifier in json.dumps(result.evidence.grounding.data)
    finally:
        current_events.reset(token)


@pytest.mark.parametrize("error_name", ["LLMOutputError", "LLMRequestError"])
async def test_actor_recovers_from_model_errors_with_explicit_fake(sites, monkeypatch, error_name):
    from disputedesk import llm

    case, key, raw = _target("shopdash")
    recorded = []
    _fake_model(monkeypatch, "shopdash", case, key, raw, recorded)
    from disputedesk.browser import actor, extract

    actual_actor, actual_extract = actor.complete_json, extract.complete_json
    actor_calls = extract_calls = 0

    def fake_actor(*args):
        nonlocal actor_calls
        actor_calls += 1
        if actor_calls == 1:
            raise getattr(llm, error_name)("synthetic test failure")
        return actual_actor(*args)

    def fake_extract(*args):
        nonlocal extract_calls
        extract_calls += 1
        if extract_calls == 1:
            raise getattr(llm, error_name)("synthetic test failure")
        return actual_extract(*args)

    monkeypatch.setattr(actor, "complete_json", fake_actor)
    monkeypatch.setattr(extract, "complete_json", fake_extract)
    events = EventBuffer()
    token = current_events.set(events)
    try:
        async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
            result = await BrowserActor(session).run(
                "Read the order", site="shopdash", extract_key=key
            )
        # Extraction failure is returned as missing evidence; repeating a no-progress
        # action may then terminate safely. Both failures must be recorded, never raised.
        assert result.actions >= 2
        assert (
            sum(
                e.type == "browser.action.refused"
                and e.payload.get("reason")
                == (
                    "model output invalid"
                    if error_name == "LLMOutputError"
                    else "model provider unavailable or rate limited"
                )
                for e in events.events
            )
            == 2
        )
    finally:
        current_events.reset(token)


async def test_three_identical_failed_actions_stop_with_no_progress(sites, monkeypatch):
    async with BrowserSession(sites.settings, screenshot_root=sites.root / "shots") as session:
        case, key, raw = _target("shopdash")
        await session.goto(sites.settings.shopdash_url + "/orders/" + raw["order_id"])
        snapshot = await snapshot_page(session.page, session.policy)
        refund = next(e for e in snapshot.elements if e.label == "Issue refund")

        def fake_complete(kind, system, user, schema, max_tokens):
            assert sites.settings.shopdash_url + "/customers/{customer_id}" in system
            return BrowserAction(action="click", id=refund.id)

        monkeypatch.setattr("disputedesk.browser.actor.complete_json", fake_complete)
        result = await BrowserActor(session).run(
            "Read order", site="shopdash", extract_key=key, page=session.page
        )
        assert not result.success and result.reason == "no progress" and result.actions == 3


async def test_approved_letter_chunks_still_enforce_each_fill_limit(sites):
    from test_approval_token import FakePool

    from disputedesk.schemas import Packet
    from disputedesk.security.approval_token import packet_hash, sign_token, verified_permit

    case = generate()["dev"][0]
    letter = ("Verified. " * 50) * 3  # Three identical 500-character approved chunks.
    packet = Packet(
        dispute_id=case["dispute"]["dispute_id"],
        decision="accept",
        strategy="delivery",
        rationale="Synthetic unit packet",
        confidence=0.8,
        letter=letter,
        evidence=[],
    )
    token = sign_token(
        sites.settings.approval_secret.get_secret_value(),
        "unit-chunks",
        packet_hash(packet),
        packet.decision,
    )
    permit = await verified_permit(sites.settings, FakePool(), "unit-chunks", packet, token)
    async with BrowserSession(
        sites.settings, screenshot_root=sites.root / "shots", mode="submit", permit=permit
    ) as session:
        await session.goto(sites.settings.payport_url + "/disputes/" + packet.dispute_id)
        snapshot = await snapshot_page(session.page, session.policy)
        field = next(e for e in snapshot.elements if e.name == "letter")
        actor = BrowserActor(session)
        with pytest.raises(PolicyViolation, match="500"):
            await actor.execute(BrowserAction(action="fill", id=field.id, text=letter), snapshot)
        for offset in range(0, len(letter), 500):
            await actor.execute(
                BrowserAction(action="fill", id=field.id, text=letter[offset : offset + 500]),
                snapshot,
            )
        assert await session.page.locator('textarea[name="letter"]').input_value() == letter
        with pytest.raises(PolicyViolation, match="approved letter chunk"):
            await actor.execute(
                BrowserAction(action="fill", id=field.id, text="tampered"), snapshot
            )
