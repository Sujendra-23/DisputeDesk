"""LLM-as-judge for rebuttal letters (spec §10), using OpenAI JUDGE_MODEL.

The judge is a different model family from the agent (NIM Nemotron writes the
letters), which limits self-preference bias. Each letter is scored 1-5 on four
criteria against the facts the agent had: the processor's dispute record (the
public PayPort fields, never the gold label) and the evidence packet. Version 1 of
the judge saw only the packet and penalized true dispute IDs and dates as
unsupported; that run is kept as *_judge_v1_no_dispute_record.json for the report.
Tokens and cost are recorded.
  PYTHONPATH=. uv run python -m evals.judge evals/results/<run>.json [--run 1]
Writes <run>_judge.json next to the results file.
"""

import argparse
import json
from pathlib import Path

from openai import OpenAI
from pydantic import BaseModel, Field

from disputedesk.config import get_settings
from disputedesk.llm import MOST_EXPENSIVE, OPENAI_PRICES
from disputedesk.schemas import Dispute
from disputedesk.security.pii import mask

CRITERIA = ("grounded", "addresses_reason_code", "no_unsupported_claims", "tone")
RUBRIC = """You grade a merchant's chargeback response letter. Score each criterion 1-5:
- grounded: every factual claim in the letter is supported by the supplied dispute record
  or evidence facts (5 = all claims supported, 1 = mostly unsupported).
- addresses_reason_code: the letter answers the card-network reason code's actual question
  (e.g. 13.1 = was it delivered; 10.4 = is the cardholder linked to prior undisputed orders).
- no_unsupported_claims: no invented facts, amounts, dates, policies or legal claims
  (5 = none, 1 = several).
- tone: professional, concise, non-hostile, appropriate for an issuer reviewer.
An "accept" letter should concede plainly and is graded on the same criteria.
Return JSON: {"grounded": n, "addresses_reason_code": n, "no_unsupported_claims": n,
"tone": n, "justification": "one or two sentences"}."""


class Grade(BaseModel):
    grounded: int = Field(ge=1, le=5)
    addresses_reason_code: int = Field(ge=1, le=5)
    no_unsupported_claims: int = Field(ge=1, le=5)
    tone: int = Field(ge=1, le=5)
    justification: str = ""


def dispute_records(split: str) -> dict[str, dict]:
    """The PayPort dispute fields the agent read (schemas.Dispute), without gold labels."""
    scenarios = json.loads(Path(f"data/scenarios/{split}.json").read_text())
    return {
        row["dispute"]["dispute_id"]: {
            key: value for key, value in row["dispute"].items() if key in Dispute.model_fields
        }
        for row in scenarios
    }


def grade_letter(client: OpenAI, model: str, case: dict, dispute: dict) -> tuple[Grade, dict]:
    payload = {
        "dispute_record": dispute,
        "decision": case["decision"],
        "strategy": case["strategy"],
        "evidence": case["packet_evidence"],
        "letter": case["letter"],
    }
    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": RUBRIC},
            {"role": "user", "content": mask(json.dumps(payload, indent=2, default=str))},
        ],
        response_format={"type": "json_object"},
        reasoning_effort="low",
        max_completion_tokens=2000,
    )
    content = response.choices[0].message.content or "{}"
    grade = Grade.model_validate_json(content[content.find("{") : content.rfind("}") + 1])
    usage = {
        "prompt_tokens": response.usage.prompt_tokens,
        "completion_tokens": response.usage.completion_tokens,
    }
    price_in, price_out = OPENAI_PRICES.get(model, MOST_EXPENSIVE)
    usage["cost_usd"] = (
        usage["prompt_tokens"] * price_in + usage["completion_tokens"] * price_out
    ) / 1_000_000
    return grade, usage


def main(results: Path, run: int) -> Path:
    settings = get_settings()
    client = OpenAI(
        api_key=settings.openai_api_key.get_secret_value(),
        default_headers={"Accept-Encoding": "gzip"},  # Python 3.14 decompression workaround.
        max_retries=3,
    )
    report = json.loads(results.read_text())
    cases = [c for c in report["runs"][run - 1]["cases"] if c.get("letter")]
    disputes = dispute_records(report["split"])
    grades, cost = [], 0.0
    for case in cases:
        grade, usage = grade_letter(
            client, settings.judge_model, case, disputes[case["dispute_id"]]
        )
        cost += usage["cost_usd"]
        grades.append(
            {
                "letter_id": case["dispute_id"],
                "decision": case["decision"],
                "correct_decision": case["decision"] == case["gold"]["decision"],
                **grade.model_dump(),
                **usage,
            }
        )
        print(case["dispute_id"], {k: getattr(grade, k) for k in CRITERIA}, flush=True)
    means = {k: sum(g[k] for g in grades) / len(grades) for k in CRITERIA} if grades else {}
    output = results.with_name(results.stem + "_judge.json")
    output.write_text(
        json.dumps(
            {
                "judge_model": settings.judge_model,
                "source": str(results),
                "run": run,
                "letters": len(grades),
                "means": means,
                "cost_usd": cost,
                "grades": grades,
            },
            indent=2,
        )
    )
    print(f"means {means} · cost ${cost:.4f} · wrote {output}")
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("--run", type=int, default=1)
    args = parser.parse_args()
    main(args.results, args.run)
