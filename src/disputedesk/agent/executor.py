"""Execute planned browser research and merge independently grounded source records."""

import json

from disputedesk.browser.actor import BrowserActor
from disputedesk.browser.extract import ExtractionResult, extract_payment_reference, source_site
from disputedesk.browser.session import BrowserSession
from disputedesk.events import emit, flush_current
from disputedesk.rules import evaluate
from disputedesk.schemas import EvidenceBundle, EvidenceKey, EvidenceSource, PaymentOrder, Plan
from disputedesk.security.limits import BudgetExceeded

K = EvidenceKey


def _union(old: list, new: list, fields: tuple[str, ...]) -> list:
    records = {tuple(str(row.get(k)) for k in fields): row for row in [*old, *new]}
    return list(records.values())


def merge_evidence(bundle: EvidenceBundle, extraction: ExtractionResult) -> EvidenceBundle:
    """Union histories/pages and charge mappings; never mark an unseen page as read."""
    if not extraction.grounding.usable:
        return bundle
    key, value = extraction.key, extraction.grounding.data
    data = bundle.model_dump(mode="json")
    old = data.get(key.value)
    if key == K.PRIOR_TRANSACTIONS and old:
        value = {
            "transactions": _union(old["transactions"], value["transactions"], ("order_id",)),
            "pages_viewed": sorted(set(old["pages_viewed"]) | set(value["pages_viewed"])),
            "total_pages": max(old["total_pages"], value["total_pages"]),
        }
    elif key in {K.DELIVERY_TRACKING, K.PRODUCT_DESCRIPTION}:
        value = _union(
            old or [], [value], ("tracking_number",) if key == K.DELIVERY_TRACKING else ("sku",)
        )
    elif key == K.DISTINCT_ORDERS:
        value = _union(old or [], value, ("charge_id",))
    elif key == K.REFUNDS:
        value = _union(old or [], value, ("charge_id", "created_at", "amount"))
    elif key in {K.ADDRESS_CHANGE_REQUEST, K.CANCELLATION_MESSAGES, K.USAGE_LOGS}:
        value = _union(old or [], value, ("date", "category", "text", "action"))
    if key == K.AVS_CVV_MATCH:
        # This optional supplementary key is not part of the verifier's EvidenceBundle.
        return bundle
    data[key.value] = value
    if key == K.ORDER_DETAILS and value.get("refunds") is not None:
        data["refunds"] = _union(
            data.get("refunds") or [], value["refunds"], ("charge_id", "created_at", "amount")
        )
    merged = EvidenceBundle.model_validate(data)
    source = EvidenceSource(url=extraction.source_url, screenshot=extraction.screenshot)
    if source not in merged.sources.setdefault(key, []):
        merged.sources[key].append(source)
    if key == K.ORDER_DETAILS and merged.refunds is not None:
        if source not in merged.sources.setdefault(K.REFUNDS, []):
            merged.sources[K.REFUNDS].append(source)
    return merged


def known_identifiers(bundle: EvidenceBundle) -> dict[str, list[str]]:
    """Pass every known ID with its semantic field name, including nested earlier evidence."""
    keys = {
        "dispute_id",
        "order_id",
        "order_reference",
        "customer_id",
        "tracking_number",
        "sku",
        "charge_id",
        "duplicate_charge_id",
    }
    found: dict[str, set[str]] = {}

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in keys and item:
                    found.setdefault(key, set()).add(str(item))
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(bundle.model_dump(mode="json"))
    return {k: sorted(v) for k, v in found.items()}


def research_goal(goal: str, bundle: EvidenceBundle, key: K, feedback: str = "") -> str:
    primary = bundle.dispute.model_dump(mode="json")
    coverage = {
        "history_pages_viewed": sorted(bundle.prior_transactions.pages_viewed)
        if bundle.prior_transactions
        else [],
        "tracking_already_read": [r.tracking_number for r in bundle.delivery_tracking or []],
        "product_skus_already_read": [r.sku for r in bundle.product_description or []],
        "charge_mappings_already_read": [r.charge_id for r in bundle.distinct_orders or []],
    }
    return (
        goal
        + "\nPrimary dispute/order references: "
        + json.dumps(primary)
        + "\nEvery already known ID (reuse these instead of guessing): "
        + json.dumps(known_identifiers(bundle))
        + "\nAlready collected coverage; target missing records: "
        + json.dumps(coverage)
        + "\nVerifier feedback: "
        + feedback
    )


async def execute_plan(state: dict, session: BrowserSession) -> dict:
    bundle = EvidenceBundle.model_validate(state["evidence"])
    results = []
    stopped = False
    for step in Plan.model_validate(state["plan"]).steps:
        try:
            if (
                step.evidence_key == K.ADDRESS_CHANGE_REQUEST
                and bundle.dispute.reason_code == "13.1"
            ):
                current = evaluate(bundle.dispute.reason_code, bundle)
                if K.ADDRESS_CHANGE_REQUEST not in current.missing:
                    results.append(
                        {
                            "id": step.id,
                            "success": True,
                            "reason": "Conditional messages deferred: no verified address mismatch",
                        }
                    )
                    continue
            if step.evidence_key == K.REFUNDS and bundle.refunds is not None:
                results.append(
                    {"id": step.id, "success": True, "reason": "Already checked on order page"}
                )
                continue
            if step.evidence_key == K.DISTINCT_ORDERS:
                for charge_id in (bundle.dispute.charge_id, bundle.dispute.duplicate_charge_id):
                    already = {r.charge_id for r in bundle.distinct_orders or []}
                    if not charge_id or charge_id in already:
                        continue
                    mapping = await extract_payment_reference(session, charge_id)
                    if not mapping.passed:
                        continue
                    order_id = mapping.data["order_id"]
                    payment_url = session.page.url
                    # Only this charge and its grounded order: the disputed order's ID is
                    # deliberately absent so the model cannot confuse the two orders.
                    result = await BrowserActor(
                        session, step_id=f"v{state['plan']['version']}:{step.id}:{charge_id}"
                    ).run(
                        f"Open ShopDash order {order_id}, the order that payment {charge_id} "
                        f"paid for, and extract key=distinct_orders for order {order_id} only.",
                        site="shopdash",
                        extract_key=K.DISTINCT_ORDERS,
                        target_order_id=order_id,
                    )
                    if result.success:
                        records = [
                            PaymentOrder.model_validate(v) for v in result.evidence.grounding.data
                        ]
                        record = next((r for r in records if r.order.order_id == order_id), None)
                        if record:
                            record.charge_id = (
                                charge_id  # Bound by the separate grounded payment page.
                            )
                            result.evidence.grounding.data = [record.model_dump(mode="json")]
                            bundle = merge_evidence(bundle, result.evidence)
                            bundle.sources[K.DISTINCT_ORDERS].append(
                                EvidenceSource(url=payment_url)
                            )
                mapped = {r.charge_id for r in bundle.distinct_orders or []}
                required = {bundle.dispute.charge_id, bundle.dispute.duplicate_charge_id}
                results.append({"id": step.id, "success": required <= mapped})
                continue
            result = await BrowserActor(
                session, step_id=f"v{state['plan']['version']}:{step.id}"
            ).run(
                research_goal(step.goal, bundle, step.evidence_key, state.get("feedback", "")),
                # Code, not the planner, knows which site holds each evidence type.
                site=source_site(step.evidence_key),
                extract_key=step.evidence_key,
                verified_dispute=bundle.dispute,
            )
            if result.success and result.evidence:
                bundle = merge_evidence(bundle, result.evidence)
            results.append({"id": step.id, "success": result.success, "reason": result.reason})
        except BudgetExceeded:
            # Keep evidence gathered so far; the graph records the run as budget_exhausted.
            results.append({"id": step.id, "success": False, "reason": "BudgetExceeded"})
            stopped = True
        except Exception as error:
            # Browser/model/provider failures leave the key missing; no raw exception bodies.
            results.append({"id": step.id, "success": False, "reason": type(error).__name__})
        finally:
            emit("step.result", results[-1] if results else {"id": step.id, "success": False})
            await flush_current()
        if stopped:
            break
    update = {"evidence": bundle.model_dump(mode="json"), "step_results": results}
    if stopped:
        update["status"] = "budget_exhausted"
    return update
