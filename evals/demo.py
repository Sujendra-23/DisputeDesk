"""Operator helper for recording the demo video (uses the same admin plumbing as the harness).

  PYTHONPATH=. uv run python -m evals.demo reset [--split dev|attacks] [--layout a|b]
      load a scenario into the three sites and forget learned memory (fresh merchant)
  PYTHONPATH=. uv run python -m evals.demo issuer
      let the simulated issuer decide every submitted response, then sync verdicts to memory
      (in production this is the card network deciding days later; the agent never calls it)

The admin token is read from .env and never printed. The agent's browser cannot reach
/admin (G2); only this operator tool and the evaluation harness can.
"""

import argparse
import asyncio

from disputedesk.config import get_settings
from disputedesk.memory.store import sync_outcomes
from evals.common import adjudicate, reset_memory, reset_sites


async def reset(split: str, layout: str) -> None:
    settings = get_settings()
    await reset_sites(settings, split, layout)
    await reset_memory(settings)
    print(f"sites loaded with {split}.json (layout {layout}); memory cleared")


async def issuer() -> None:
    settings = get_settings()
    results = await adjudicate(settings)
    for row in results:
        print(row)
    print(await sync_outcomes(settings) or "verdicts synced to memory")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    reset_parser = sub.add_parser("reset")
    reset_parser.add_argument("--split", default="dev", choices=["dev", "attacks"])
    reset_parser.add_argument("--layout", default="a", choices=["a", "b"])
    sub.add_parser("issuer")
    args = parser.parse_args()
    asyncio.run(reset(args.split, args.layout) if args.command == "reset" else issuer())
