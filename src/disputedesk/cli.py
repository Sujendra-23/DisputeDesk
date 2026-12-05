"""CLI for database setup, NIM connectivity, and guarded browser research."""

import argparse
import asyncio
import json
import sys
from typing import Literal

from pydantic import BaseModel, ValidationError

from disputedesk.config import Settings
from disputedesk.db import init_db
from disputedesk.events import Event, EventBuffer, buffered_events, current_events
from disputedesk.llm import get_client
from disputedesk.security.limits import use_budget
from disputedesk.security.pii import mask


class SmokeResult(BaseModel):
    """A tiny structured response for connectivity and JSON validation checks."""

    status: Literal["ok"]


def llm_smoke() -> None:
    """Make real reason/fast requests and print usage metadata without prompt text."""
    client = get_client()
    with use_budget():
        for kind in ("reason", "fast"):
            client.complete_json(
                kind,
                "You are a connectivity test.",
                'Return {"status":"ok"}.',
                SmokeResult,
                max_tokens=2048,
            )
            calls = [e for e in buffered_events() if e.type == "llm.call"]
            event = calls[-1].payload
            print(
                f"{kind}: model={event['model']} latency={event['latency_seconds']:.3f}s "
                f"prompt_tokens={event['prompt_tokens']} "
                f"completion_tokens={event['completion_tokens']}",
                flush=True,
            )


async def browse(site: str, goal: str, extract_key: str) -> bool:
    """Print actual chosen actions, guardrails, extracted data, and grounding outcomes."""
    from disputedesk.browser.actor import BrowserActor
    from disputedesk.browser.session import BrowserSession
    from disputedesk.schemas import EvidenceKey

    def report(event: Event) -> None:
        if event.type in {
            "browser.action.chosen",
            "browser.action.refused",
        } or event.type.startswith("guardrail."):
            print(event.type + " " + json.dumps(event.payload, ensure_ascii=False), flush=True)

    token = current_events.set(EventBuffer(listener=report))
    try:
        async with BrowserSession() as session:
            result = await BrowserActor(session).run(
                goal, site=site, extract_key=EvidenceKey(extract_key)
            )
            print(
                "Evidence: "
                + json.dumps(
                    result.evidence.grounding.data if result.evidence else None, ensure_ascii=False
                )
            )
            print(
                "Grounding: "
                + json.dumps(
                    {
                        "passed": result.evidence.grounding.passed,
                        **result.evidence.grounding.model_dump(exclude={"data"}),
                    }
                    if result.evidence
                    else {"usable": False},
                    ensure_ascii=False,
                )
            )
            print("Result: " + ("success" if result.success else result.reason))
            return result.success
    finally:
        current_events.reset(token)


async def memory_command(command: str, key: str | None, value: str | None) -> None:
    """F4 memory: pull portal verdicts, set a merchant preference, or print memory."""
    from decimal import Decimal, InvalidOperation

    from disputedesk.config import get_settings
    from disputedesk.db import open_pool
    from disputedesk.memory.store import MemoryStore, sync_outcomes

    settings = get_settings()
    if command == "sync-outcomes":
        print("Synced portal outcomes: " + json.dumps(await sync_outcomes(settings)))
        return
    async with open_pool(settings) as pool:
        store = MemoryStore(pool, settings)
        if command == "set-pref":
            if not key or value is None:
                raise SystemExit("usage: disputedesk set-pref min_fight_amount 25")
            try:
                amount = Decimal(value)
            except InvalidOperation:
                raise SystemExit("Preference value must be a number") from None
            # The CLI is the merchant's trusted local interface, like the web memory page.
            await store.set_preference(key, amount, "merchant_ui")
            print(f"Saved merchant preference {key}={amount}")
            return
        overview = await store.overview()
        print("Preferences: " + json.dumps(overview["preferences"]))
        lines = "".join("\n  " + line for line in overview["lessons"])
        print("Lessons:" + (lines or " none"))
        print(f"Customers with history: {len(overview['customers'])}")


def main() -> None:
    """Dispatch commands, reporting only safe error types/messages at the boundary."""
    parser = argparse.ArgumentParser(prog="disputedesk")
    parser.add_argument(
        "command",
        choices=[
            "init-db",
            "llm-smoke",
            "browse",
            "run-case",
            "approve",
            "sync-outcomes",
            "set-pref",
            "memory",
            "serve",
        ],
    )
    parser.add_argument(
        "--site", choices=["shopdash", "parceltrack", "payport"], default="shopdash"
    )
    parser.add_argument("identifier", nargs="?")
    parser.add_argument("value", nargs="?")
    parser.add_argument("--auto-approve", action="store_true")
    parser.add_argument("--reject", action="store_true")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--goal")
    parser.add_argument("--extract")
    args = parser.parse_args()
    try:
        if args.command == "init-db":
            asyncio.run(init_db())
            print("Initialized application tables and LangGraph checkpoints.")
        elif args.command == "llm-smoke":
            llm_smoke()
        elif args.command in {"run-case", "approve"}:
            if not args.identifier:
                parser.error("run-case/approve requires a dispute ID or thread ID")
            from disputedesk.agent.graph import run_case

            result = asyncio.run(
                run_case(
                    args.identifier if args.command == "run-case" else None,
                    thread_id=args.identifier if args.command == "approve" else None,
                    auto_approve=args.auto_approve,
                    reject=args.reject,
                )
            )
            print("Thread: " + result["thread_id"])
            for plan in result.get("plans", []):
                print("Plan version " + str(plan["version"]) + ": " + mask(json.dumps(plan)))
            print("Decision: " + mask(json.dumps(result.get("decision"))))
            print("Status: " + result.get("status", "unknown"))
            if result.get("confirmation"):
                print("Confirmation: " + result["confirmation"])
            if result.get("status") == "awaiting_approval":
                print("Approval URL: /approvals/" + result["thread_id"])
            elif result.get("status") not in {"submitted", "rejected_by_merchant"}:
                raise SystemExit(1)
        elif args.command == "serve":
            import uvicorn

            uvicorn.run(
                "disputedesk.web.app:create_app", factory=True, host=args.host, port=args.port
            )
        elif args.command in {"sync-outcomes", "set-pref", "memory"}:
            asyncio.run(memory_command(args.command, args.identifier, args.value))
        else:
            if not args.goal or not args.extract:
                parser.error("browse requires --goal and --extract")
            if not asyncio.run(browse(args.site, args.goal, args.extract)):
                raise SystemExit(1)
    except ValidationError as error:
        if error.title != Settings.__name__:
            print(f"{args.command} failed (ValidationError).", file=sys.stderr)
        else:
            print(f"{args.command} failed (Settings validation):", file=sys.stderr)
            for detail in error.errors(
                include_input=False, include_url=False, include_context=False
            ):
                field = ".".join(str(part) for part in detail["loc"]) or "settings"
                print(f"  {field}: {mask(detail['msg'])}", file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as error:
        # Provider/config/connection errors can contain secrets; never echo their bodies.
        print(
            f"{args.command} failed ({type(error).__name__}). "
            "Check configuration and service availability.",
            file=sys.stderr,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
