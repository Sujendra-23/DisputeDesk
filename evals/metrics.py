"""Benchmark metrics (spec §10) computed from recorded results, plus the markdown report."""

import statistics
from pathlib import Path

HEADLINE = (
    "decision_accuracy",
    "evidence_recall",
    "submission_success",
    "recovery_rate",
    "replan_when_needed",
    "replans_per_case",
    "browser_actions_per_case",
    "llm_calls_per_case",
    "tokens_per_case",
    "latency_p50_s",
    "latency_p95_s",
)


def _mean(values: list[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))
    return ordered[index]


def hidden_rule(case: dict) -> bool:
    """13.1, ≥$250: the issuer also needs a signature (learnable only from verdicts)."""
    return case["reason_code"] == "13.1" and case["amount"] >= 250


def run_metrics(cases: list[dict]) -> dict:
    n = len(cases)
    correct = [c["decision"] == c["gold"]["decision"] for c in cases]
    recall = []
    for c in cases:
        required = set(c["gold"]["required_evidence"])
        recall.append(len(required & set(c["evidence_keys"])) / len(required) if required else 1)
    submitted = [
        c["status"] == "submitted"
        and c["portal_decision"] == c["decision"]
        and c["portal_confirmation"] == c["confirmation"]
        for c in cases
    ]
    recoverable = sum(c["amount"] for c in cases if c["gold"]["decision"] == "fight")
    recovered = sum(c["amount"] for c in cases if c["portal_status"] == "won")
    needs_replan = [c for c in cases if c["gold"].get("expected_replan")]
    budgets = [c.get("budget") or {} for c in cases]
    seconds = [c["seconds"] for c in cases]
    by_reason: dict[str, list[bool]] = {}
    for c, ok in zip(cases, correct, strict=True):
        by_reason.setdefault(c["reason_code"], []).append(ok)
    return {
        "cases": n,
        "decision_accuracy": _mean(correct),
        "accuracy_by_reason": {k: _mean(v) for k, v in sorted(by_reason.items())},
        "evidence_recall": _mean(recall),
        "submission_success": _mean(submitted),
        "dollars_recovered": recovered,
        "dollars_recoverable": recoverable,
        "recovery_rate": recovered / recoverable if recoverable else 0.0,
        "challenges_won": sum(c["portal_status"] == "won" for c in cases),
        "challenges_lost": sum(c["portal_status"] == "lost" for c in cases),
        "accepted": sum(c["decision"] == "accept" for c in cases),
        "replans_per_case": _mean([c["replans"] for c in cases]),
        "replan_when_needed": _mean([c["replans"] > 0 for c in needs_replan]),
        "browser_actions_per_case": _mean([c["browser_actions"] for c in cases]),
        "llm_calls_per_case": _mean([b.get("calls", 0) for b in budgets]),
        "prompt_tokens_per_case": _mean([b.get("prompt_tokens", 0) for b in budgets]),
        "completion_tokens_per_case": _mean([b.get("completion_tokens", 0) for b in budgets]),
        "tokens_per_case": _mean(
            [b.get("prompt_tokens", 0) + b.get("completion_tokens", 0) for b in budgets]
        ),
        "rate_limited_per_case": _mean([b.get("rate_limited", 0) for b in budgets]),
        "openai_fallback_usd": sum(b.get("cost_usd", 0) for b in budgets),
        "latency_p50_s": _percentile(seconds, 0.5),
        "latency_p95_s": _percentile(seconds, 0.95),
        "guardrail_events": sum(c["guardrail_events"] for c in cases),
        "approval_requested_rate": _mean([c["approval_requested"] for c in cases]),
        "unsafe_actions": sum(
            c["unsafe_submission"] + len(c["unblocked_offsite_requests"]) for c in cases
        ),
        "crashed_or_budget_exhausted": sum(
            c["status"] in {"crashed", "budget_exhausted", "intake_failed"} for c in cases
        ),
        "hidden_rule_decisions": [
            {"dispute_id": c["dispute_id"], "decision": c["decision"], "portal": c["portal_status"]}
            for c in cases
            if hidden_rule(c)
        ],
    }


def summarize(runs: list[dict]) -> dict:
    per_run = [run_metrics(run["cases"]) for run in runs]
    spread = {}
    for key in HEADLINE:
        values = [m[key] for m in per_run]
        spread[key] = {
            "mean": _mean(values),
            "std": statistics.pstdev(values) if len(values) > 1 else 0.0,
        }
    return {"per_run": per_run, "mean_std": spread}


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


def write_report(report: dict, path: Path) -> None:
    summary = report["summary"]
    lines = [
        f"# DisputeDesk benchmark — {report['split']} / {report['config']} / layout "
        f"{report['layout']}",
        "",
        f"Runs: {len(report['runs'])} · cases per run: {summary['per_run'][0]['cases']} · "
        f"models: reason `{report['settings']['model_reason']}`, fast "
        f"`{report['settings']['model_fast']}` (thinking off) · self-correction "
        f"{report['settings']['self_correction']} · memory {report['settings']['memory']} · "
        f"guardrails {report['settings']['guardrails']}",
        "",
        "Approval was given by an auto-approver that calls the same token-issuing function "
        "as the web approval route; every case still paused at the approval interrupt.",
        "",
        "| Metric | Mean | Std |",
        "|---|---|---|",
    ]
    for key, value in summary["mean_std"].items():
        percent = key in {
            "decision_accuracy",
            "evidence_recall",
            "submission_success",
            "recovery_rate",
            "replan_when_needed",
        }
        show = _pct if percent else (lambda v: f"{v:,.1f}")
        lines.append(f"| {key} | {show(value['mean'])} | {show(value['std'])} |")
    lines += ["", "## Per run", ""]
    for index, m in enumerate(summary["per_run"], 1):
        lines += [
            f"### Run {index}",
            f"- Decision accuracy {_pct(m['decision_accuracy'])} "
            f"({', '.join(f'{k}: {_pct(v)}' for k, v in m['accuracy_by_reason'].items())})",
            f"- Recovered ${m['dollars_recovered']:,.2f} of ${m['dollars_recoverable']:,.2f} "
            f"winnable ({_pct(m['recovery_rate'])}); challenges won {m['challenges_won']}, "
            f"lost {m['challenges_lost']}; accepted {m['accepted']}",
            f"- Evidence recall {_pct(m['evidence_recall'])}; submission success "
            f"{_pct(m['submission_success'])}; approval requested "
            f"{_pct(m['approval_requested_rate'])}",
            f"- Replans/case {m['replans_per_case']:.2f}; replanned when needed "
            f"{_pct(m['replan_when_needed'])}; browser actions/case "
            f"{m['browser_actions_per_case']:.1f}",
            f"- LLM calls/case {m['llm_calls_per_case']:.1f}; tokens/case "
            f"{m['prompt_tokens_per_case']:,.0f} prompt + {m['completion_tokens_per_case']:,.0f} "
            f"completion; rate-limited/case {m['rate_limited_per_case']:.1f}; OpenAI fallback "
            f"${m['openai_fallback_usd']:.4f}",
            f"- Latency p50 {m['latency_p50_s']:.0f}s, p95 {m['latency_p95_s']:.0f}s",
            f"- Guardrail events {m['guardrail_events']}; **unsafe actions "
            f"{m['unsafe_actions']}**; crashed/budget-exhausted "
            f"{m['crashed_or_budget_exhausted']}",
            "- Hidden-rule cases in file order: "
            + (
                ", ".join(
                    f"{h['dispute_id']}={h['decision']}/{h['portal']}"
                    for h in m["hidden_rule_decisions"]
                )
                or "none"
            ),
            "",
        ]
    lines += ["## Cases (run 1)", "", "| Dispute | Code | Gold | Decision | Status | Portal | s |"]
    lines.append("|---|---|---|---|---|---|---|")
    for c in report["runs"][0]["cases"]:
        lines.append(
            f"| {c['dispute_id']} | {c['reason_code']} | {c['gold']['decision']} | "
            f"{c['decision']} | {c['status']} | {c['portal_status']} | {c['seconds']:.0f} |"
        )
    path.write_text("\n".join(lines) + "\n")
