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
    emit("verify.result", result.model_dump(mode="json"))
    return {"rule_result": result.model_dump(mode="json"), "feedback": details}
