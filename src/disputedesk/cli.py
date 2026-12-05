"""Phase 0 CLI: initialize Postgres and smoke-test both real NIM model modes."""

import argparse
import asyncio
import sys
from typing import Literal

from pydantic import BaseModel, ValidationError

from disputedesk.config import Settings
from disputedesk.db import init_db
from disputedesk.events import buffered_events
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


def main() -> None:
    """Dispatch commands, reporting only safe error types/messages at the boundary."""
    parser = argparse.ArgumentParser(prog="disputedesk")
    parser.add_argument("command", choices=["init-db", "llm-smoke"])
    args = parser.parse_args()
    try:
        if args.command == "init-db":
            asyncio.run(init_db())
            print("Initialized application tables and LangGraph checkpoints.")
        else:
            llm_smoke()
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
