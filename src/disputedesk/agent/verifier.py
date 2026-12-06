"""Public-rule verification and precise feedback for replanning."""

from disputedesk.events import emit
from disputedesk.rules import evaluate
from disputedesk.schemas import EvidenceBundle


def verify_evidence(state: dict) -> dict:
    bundle = EvidenceBundle.model_validate(state["evidence"])
    result = evaluate(bundle.dispute.reason_code, bundle)
    details = result.explanation
    if result.missing:
        details += " Missing evidence keys: " + ", ".join(k.value for k in result.missing) + "."
    if result.contradictions:
        details += " Contradictions: " + "; ".join(result.contradictions)
    if bundle.order_details and bundle.order_details.shipments:
        fetched = {r.tracking_number for r in bundle.delivery_tracking or []}
        missing = [
            r.tracking_number
            for r in bundle.order_details.shipments
            if r.tracking_number not in fetched
        ]
        if missing:
            details += " Unfetched tracking numbers: " + ", ".join(missing)
    if bundle.prior_transactions and not bundle.prior_transactions.complete:
        history = bundle.prior_transactions
        details += " Unviewed history pages: " + str(
            sorted(set(range(1, history.total_pages + 1)) - history.pages_viewed)
        )
    rule_result = result.model_dump(mode="json")
    emit("verify.result", rule_result)
    stalled = is_stalled(state, rule_result, details)
    if stalled:
        emit("verify.stalled", {"status": result.status, "feedback": details})
    return {"rule_result": rule_result, "feedback": details, "stalled": stalled}


def is_stalled(state: dict, rule_result: dict, feedback: str) -> bool:
    """F1 stop rule: an unsatisfiable verdict repeated unchanged after a re-check is final.

    One re-plan re-checks an unsatisfiable verdict (it may come from an extraction
    mistake). If the re-check yields the identical verdict and feedback, another
    re-plan cannot add evidence, so the graph decides instead of looping until the
    LLM-call budget runs out. Missing evidence is not covered: a browser retry can
    still fetch it.
    """
    previous = state.get("rule_result") or {}
    return (
        rule_result["status"] == "unsatisfiable"
        and previous.get("status") == "unsatisfiable"
        and previous.get("explanation") == rule_result["explanation"]
        and state.get("feedback") == feedback
    )
