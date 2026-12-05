"""Make the human-grading sheet for judge calibration (spec §10).

Picks 15 letters from one benchmark run with a fixed rule (3 per reason code: the
first fight, the first accept, then the next letter in ID order), and writes:
  evals/human_letters.md   - each letter with the dispute record, evidence and rubric
  evals/human_labels.csv   - blank 1-5 scores for the student to fill in by hand
The student grades without looking at the judge's scores. Existing grades are kept.
  PYTHONPATH=. uv run python -m evals.grading_sheet evals/results/<run>.json [--run 1]
"""

import argparse
import csv
import json
from pathlib import Path

from evals.judge import CRITERIA, RUBRIC, dispute_records

SHEET = Path("evals/human_letters.md")
LABELS = Path("evals/human_labels.csv")
PER_CODE = 3


def pick(cases: list[dict]) -> list[dict]:
    chosen = []
    for code in sorted({c["reason_code"] for c in cases}):
        rows = sorted((c for c in cases if c["reason_code"] == code), key=lambda c: c["dispute_id"])
        first = [next((c for c in rows if c["decision"] == d), None) for d in ("fight", "accept")]
        picked = [c for c in first if c]
        picked += [c for c in rows if c not in picked][: PER_CODE - len(picked)]
        chosen += picked
    return sorted(chosen, key=lambda c: c["dispute_id"])


def main(results: Path, run: int) -> None:
    report = json.loads(results.read_text())
    cases = [c for c in report["runs"][run - 1]["cases"] if c.get("letter")]
    disputes = dispute_records(report["split"])
    chosen = pick(cases)
    parts = [
        "# Letters to grade by hand",
        f"Source: `{results}` run {run}. Grade each letter 1-5 on the four criteria in "
        f"`{LABELS}`. Do not look at the judge's scores first.",
        "## Rubric (same as the judge's)",
        "```\n" + RUBRIC + "\n```",
    ]
    for case in chosen:
        parts += [
            f"## {case['dispute_id']} — reason {case['reason_code']}, "
            f"decision **{case['decision']}**",
            "Dispute record:\n```json\n"
            + json.dumps(disputes[case["dispute_id"]], indent=2)
            + "\n```",
            "Evidence packet:\n```json\n"
            + json.dumps(case["packet_evidence"], indent=2, default=str)
            + "\n```",
            "Letter:\n> " + case["letter"].replace("\n", "\n> "),
        ]
    SHEET.write_text("\n\n".join(parts) + "\n")
    existing = {}
    if LABELS.exists():
        with LABELS.open() as handle:
            existing = {row["letter_id"]: row for row in csv.DictReader(handle)}
    with LABELS.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["letter_id", *CRITERIA])
        writer.writeheader()
        for case in chosen:
            row = existing.get(case["dispute_id"], {})
            writer.writerow(
                {"letter_id": case["dispute_id"], **{k: row.get(k, "") for k in CRITERIA}}
            )
    print(f"wrote {SHEET} and {LABELS} ({len(chosen)} letters)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--run", type=int, default=1)
    args = parser.parse_args()
    main(args.results, args.run)
