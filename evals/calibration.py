"""Calibration (spec §10): agent decision confidence vs correctness.

  PYTHONPATH=. uv run python -m evals.calibration \\
      --results <run>.json [--results <another run>.json ...]
Uses every decided case's confidence: Brier score and a 5-bin reliability table.
"""

import argparse
import json
from pathlib import Path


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


def main(results: list[Path]) -> dict:
    report = {"agent_confidence": confidence_calibration(results)} if results else {}
    print(json.dumps(report, indent=2))
    output = Path("evals/results/calibration.json")
    output.write_text(json.dumps(report, indent=2))
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, action="append", default=[])
    args = parser.parse_args()
    main(args.results)
