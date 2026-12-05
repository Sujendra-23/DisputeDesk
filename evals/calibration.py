"""Calibration (spec §10): judge vs human grades, and agent confidence vs correctness.

  PYTHONPATH=. uv run python -m evals.calibration --judge <run>_judge.json \\
      --results <run>.json [--results <another run>.json ...]
Judge vs human uses evals/human_labels.csv (graded by the student, 1-5 per
criterion): exact agreement, within-1 agreement, and Cohen's kappa (unweighted
and quadratic-weighted), pooled over the four criteria. Agent calibration uses
every case's decision confidence: Brier score and a 5-bin reliability table.
"""

import argparse
import csv
import json
from pathlib import Path

CRITERIA = ("grounded", "addresses_reason_code", "no_unsupported_claims", "tone")
LABELS = Path("evals/human_labels.csv")


def cohen_kappa(a: list[int], b: list[int], *, weighted: bool = False) -> float:
    """Cohen's kappa on the 1-5 scale; quadratic weights if weighted."""
    categories = range(1, 6)
    n = len(a)
    if n == 0:
        return 0.0

    def weight(i: int, j: int) -> float:
        return ((i - j) ** 2) / 16 if weighted else float(i != j)

    observed = sum(weight(x, y) for x, y in zip(a, b, strict=True)) / n
    pa = {c: a.count(c) / n for c in categories}
    pb = {c: b.count(c) / n for c in categories}
    expected = sum(weight(i, j) * pa[i] * pb[j] for i in categories for j in categories)
    return 1.0 if expected == 0 else 1 - observed / expected


def judge_agreement(judge_file: Path, labels: Path = LABELS) -> dict:
    judge = {g["letter_id"]: g for g in json.loads(judge_file.read_text())["grades"]}
    human, machine = [], []
    with labels.open() as handle:
        for row in csv.DictReader(handle):
            if row["letter_id"] not in judge or not all(row.get(k) for k in CRITERIA):
                continue  # Ungraded rows are skipped, never guessed.
            for key in CRITERIA:
                human.append(int(row[key]))
                machine.append(int(judge[row["letter_id"]][key]))
    pairs = list(zip(human, machine, strict=True))
    return {
        "letters": len(pairs) // len(CRITERIA),
        "ratings": len(pairs),
        "exact_agreement": sum(h == m for h, m in pairs) / len(pairs) if pairs else None,
        "within_1_agreement": sum(abs(h - m) <= 1 for h, m in pairs) / len(pairs)
        if pairs
        else None,
        "cohen_kappa": cohen_kappa(human, machine) if pairs else None,
        "cohen_kappa_quadratic": cohen_kappa(human, machine, weighted=True) if pairs else None,
    }


def confidence_calibration(result_files: list[Path], bins: int = 5) -> dict:
    points = []
    for path in result_files:
        for run in json.loads(path.read_text())["runs"]:
            for case in run["cases"]:
                if case.get("confidence") is not None and case.get("decision"):
                    correct = case["decision"] == case["gold"]["decision"]
                    points.append((float(case["confidence"]), correct))
    if not points:
        return {"cases": 0}
    brier = sum((conf - float(ok)) ** 2 for conf, ok in points) / len(points)
    table = []
    for index in range(bins):
        low, high = index / bins, (index + 1) / bins
        inside = [(c, ok) for c, ok in points if low <= c < high or (index == bins - 1 and c == 1)]
        table.append(
            {
                "bin": f"{low:.1f}-{high:.1f}",
                "cases": len(inside),
                "mean_confidence": sum(c for c, _ in inside) / len(inside) if inside else None,
                "accuracy": sum(ok for _, ok in inside) / len(inside) if inside else None,
            }
        )
    return {"cases": len(points), "brier": brier, "reliability": table}


def main(judge_file: Path | None, results: list[Path]) -> dict:
    report = {}
    if judge_file:
        report["judge_vs_human"] = judge_agreement(judge_file)
    if results:
        report["agent_confidence"] = confidence_calibration(results)
    print(json.dumps(report, indent=2))
    output = Path("evals/results/calibration.json")
    output.write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--judge", type=Path)
    parser.add_argument("--results", type=Path, action="append", default=[])
    args = parser.parse_args()
    main(args.judge, args.results)
