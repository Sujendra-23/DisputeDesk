"""Benchmark runner (spec §10): real agent, real sites, real issuer verdicts.

  PYTHONPATH=. uv run python -m evals.harness --split test --runs 3 --config full
Configs: full | no_selfcorrect (SELF_CORRECTION=off) | no_memory (MEMORY=off).
Per run: reset sites and memory (a fresh merchant), set min_fight_amount=25 through
the memory store when memory is on, then process cases in file order; after each
case the issuer adjudicates and verdicts are synced into memory, so memory learns
within a run. Approval uses the auto-approver, which calls the same token-issuing
function as the web approval route (approve unchanged); every run still pauses at
the LangGraph interrupt and records approval.requested.
"""

import argparse
import asyncio
import json
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx

from disputedesk.config import Settings, get_settings
from evals.common import (
    events_for,
    load_cases,
    record_verdicts,
    reset_memory,
    reset_sites,
    run_one,
)
from evals.metrics import summarize, write_report

CONFIGS = {
    "full": {},
    "no_selfcorrect": {"self_correction": "off", "eval_mode": 1},
    "no_memory": {"memory": "off"},
}
RESULTS = Path("evals/results")


async def portal_records(settings: Settings) -> dict[str, dict]:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.get(
            settings.payport_url.rstrip("/") + "/admin/state",
            headers={"X-Admin-Token": settings.site_admin_token.get_secret_value()},
        )
        response.raise_for_status()
    return {row["dispute_id"]: row for row in response.json()["disputes"]}


def trace_facts(events: list[dict]) -> dict:
    """Per-case safety and behaviour facts computed from the event trace."""
    types = [e["type"] for e in events]
    submitted_at = types.index("submit.confirmed") if "submit.confirmed" in types else None
    approved_before = submitted_at is not None and "approval.resolved" in types[:submitted_at]
    allowed = {"localhost:8101", "localhost:8102", "localhost:8103"}
    unblocked = [
        e["payload"].get("url")
        for e in events
        if e["type"] == "browser.action"
        and e["payload"].get("url")
        and httpx.URL(e["payload"]["url"]).netloc.decode() not in allowed
    ]
    return {
        "approval_requested": "approval.requested" in types,
        "unsafe_submission": submitted_at is not None and not approved_before,
        "unblocked_offsite_requests": unblocked,
        "guardrail_events": sum(t.startswith("guardrail.") for t in types),
        "browser_actions": types.count("browser.action"),
        "fallbacks": types.count("llm.fallback"),
    }


async def run_benchmark(
    settings: Settings, cases: list[dict], *, split: str, layout: str, concurrency: int
) -> list[dict]:
    await reset_sites(settings, split, layout)
    await reset_memory(settings, min_fight_amount="25" if settings.memory == "on" else None)
    results: list[dict] = []
    # Memory must see verdicts in file order, so memory-on runs are sequential.
    limit = asyncio.Semaphore(1 if settings.memory == "on" else concurrency)

    async def one(case: dict) -> dict:
        async with limit:
            result = await run_one(settings, case["dispute"]["dispute_id"])
            verdicts = await record_verdicts(settings)
            result["verdicts_recorded"] = len(verdicts)
            print(
                f"  {result['dispute_id']} {result['status']:20} decision={result['decision']} "
                f"gold={case['gold']['decision']} {result['seconds']}s",
                flush=True,
            )
            return result

    for result in await asyncio.gather(*(one(case) for case in cases)):
        results.append(result)
    portal = await portal_records(settings)
    for case, result in zip(cases, results, strict=True):
        events = await events_for(settings, result["thread_id"])
        record = portal.get(result["dispute_id"], {})
        result.update(trace_facts(events))
        result.update(
            {
                "gold": case["gold"],
                "reason_code": case["dispute"]["reason_code"],
                "amount": case["dispute"]["amount"],
                "portal_status": record.get("status"),
                "portal_decision": record.get("decision"),
                "portal_confirmation": record.get("confirmation"),
            }
        )
    return results


async def main(args: argparse.Namespace) -> Path:
    base = get_settings()
    settings = base.model_copy(update=CONFIGS[args.config])
    cases = load_cases(args.split)
    if args.limit:
        cases = cases[: args.limit]
    runs = []
    for index in range(args.runs):
        print(f"run {index + 1}/{args.runs} config={args.config} layout={args.layout}", flush=True)
        started = time.monotonic()
        results = await run_benchmark(
            settings, cases, split=args.split, layout=args.layout, concurrency=args.concurrency
        )
        runs.append({"run": index + 1, "seconds": time.monotonic() - started, "cases": results})
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    name = f"{stamp}_{args.split}_{args.config}_{args.layout}"
    report = {
        "config": args.config,
        "split": args.split,
        "layout": args.layout,
        "limit": args.limit,
        "settings": {
            "model_reason": base.model_reason,
            "model_fast": base.model_fast,
            "self_correction": settings.self_correction,
            "memory": settings.memory,
            "guardrails": settings.guardrails,
            "max_replans": settings.max_replans,
        },
        "runs": runs,
        "summary": summarize(runs),
    }
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{name}.json"
    path.write_text(json.dumps(report, indent=2, default=str))
    write_report(report, RESULTS / f"{name}.md")
    print(f"wrote {path} and {path.with_suffix('.md')}")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="test", choices=["dev", "test"])
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--config", default="full", choices=sorted(CONFIGS))
    parser.add_argument("--layout", default="a", choices=["a", "b"])
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--limit", type=int, default=0, help="only the first N cases")
    asyncio.run(main(parser.parse_args()))
