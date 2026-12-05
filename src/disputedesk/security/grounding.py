"""G8: retain only values supported by visible source text, with typed validation."""

import re
import unicodedata
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ValidationError

from disputedesk.events import emit
from disputedesk.rules import normalize_address


class GroundingResult(BaseModel):
    data: dict | list | str | None
    checked: int = 0
    rejected: list[str] = []
    usable: bool = False
    enforced: bool = True

    @property
    def passed(self) -> bool:
        return self.usable and not self.rejected


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _word(value: str, text: str) -> bool:
    return re.search(r"(?<!\w)" + re.escape(value) + r"(?!\w)", text) is not None


def _timestamps(text: str) -> list[datetime]:
    output = []
    for raw in re.findall(
        r"\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?)?", text
    ):
        try:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            output.append(
                parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
            )
        except ValueError:
            pass
    for raw in re.findall(r"(?:[A-Za-z]{3,9} \d{1,2}, \d{4}|\d{1,2}/\d{1,2}/\d{4})", text):
        for fmt in ("%B %d, %Y", "%b %d, %Y", "%m/%d/%Y"):
            try:
                output.append(datetime.strptime(raw, fmt).replace(tzinfo=UTC))
                break
            except ValueError:
                continue
    return output


def appears(value: Any, text: str, field: str = "") -> bool:
    """Normalize dates, amounts and addresses without accepting identifier substrings."""
    if value is None:
        return True  # Unknown/absent, never a positive fact.
    if isinstance(value, bool):
        return any(
            _word(word, _text(text)) for word in (("yes", "true") if value else ("no", "false"))
        )
    if isinstance(value, datetime):
        normalized = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
        return normalized in _timestamps(text)
    if isinstance(value, date):
        return value in {stamp.date() for stamp in _timestamps(text)}
    if isinstance(value, (Decimal, int, float)):
        for token in re.findall(r"(?<![\w.-])\$?\d[\d,]*(?:\.\d+)?(?![\w.-])", text):
            try:
                if Decimal(token.replace("$", "").replace(",", "")) == Decimal(str(value)):
                    return True
            except InvalidOperation:
                continue
        return False
    if not str(value).strip():
        return True
    if field.endswith(("address", "shipping_address", "delivery_address")):
        return _word(normalize_address(str(value)), normalize_address(text))
    return _word(_text(str(value)), _text(text))


def bind_order_reference(
    result: GroundingResult,
    *,
    order_ids: set[str],
    reference: dict | None,
    require_reference: bool,
) -> GroundingResult:
    """Require a grounded order to match the requested order or a grounded processor mapping."""
    if not result.usable:
        return result
    data = result.data
    matches = isinstance(data, dict) and (not order_ids or data.get("order_id") in order_ids)
    if require_reference:
        matches = bool(reference) and matches
        if reference:
            matches = matches and data.get("charge_id") == reference.get("charge_id")
            if reference.get("order_reference"):
                matches = matches and data.get("order_id") == reference["order_reference"]
    if matches:
        return result
    emit(
        "guardrail.ungrounded",
        {
            "key": "order_details",
            "field": "association",
            "reason": "Order does not match the requested or verified dispute reference",
        },
    )
    return GroundingResult(
        data=None, checked=result.checked, rejected=[*result.rejected, "association"], usable=False
    )


def bind_target_order(result: GroundingResult, target_order_id: str) -> GroundingResult:
    """Keep only the charge-mapped order; another order page is never accepted for it."""
    if not result.usable or not isinstance(result.data, list):
        return result
    matching = [
        row for row in result.data if (row.get("order") or {}).get("order_id") == target_order_id
    ]
    if matching:
        return result.model_copy(update={"data": matching})
    emit(
        "guardrail.ungrounded",
        {
            "key": "distinct_orders",
            "field": "association",
            "reason": "Extracted order is not the order mapped to this charge",
        },
    )
    return GroundingResult(
        data=None, checked=result.checked, rejected=[*result.rejected, "association"], usable=False
    )


def _empty_supported(field: str, text: str) -> bool:
    field, text = field.split(".")[-1], _text(text)
    hints = {
        "refunds": ("no refunds", "no refund"),
        "shipments": ("no carrier shipment", "no shipments"),
        "items": ("no items",),
        "transactions": ("no orders", "no purchases"),
        "cancel_requests": ("no cancellation requests",),
        "usage_logs": ("no usage events",),
        "cancellation_messages": ("no customer messages",),
        "address_change_request": ("no customer messages",),
    }
    if any(hint in text for hint in hints.get(field, ())):
        return True
    # Only the extraction layer permits these keys on the complete messages page.
    if field in {"cancellation_messages", "address_change_request"}:
        category = "cancellation request" if field == "cancellation_messages" else "address change"
        if category not in text:
            return "category" in text or "conversation with" in text
    return False


def ground_model(
    model: BaseModel, visible_text: str, *, root_field: str = "evidence"
) -> GroundingResult:
    """Drop unsupported leaves, then reject records missing schema-required fields."""
    rejected: list[str] = []
    checked = 0
    dropped = object()

    def walk(value: Any, path: str) -> Any:
        nonlocal checked
        if isinstance(value, dict):
            result = {}
            for key, item in value.items():
                child_path = (
                    root_field
                    if key == "evidence" and not path
                    else f"{path}.{key}"
                    if path
                    else key
                )
                cleaned = walk(item, child_path)
                if cleaned is not dropped:
                    result[key] = cleaned
            return result
        if isinstance(value, (list, set, tuple)):
            if not value and not _empty_supported(path, visible_text):
                rejected.append(path)
                return dropped
            result = []
            for index, item in enumerate(value):
                cleaned = walk(item, f"{path}[{index}]")
                if cleaned is not dropped:
                    result.append(cleaned)
            return result
        if value is not None:
            checked += 1
        if appears(value, visible_text, path):
            return value
        rejected.append(path)
        return dropped

    raw = model.model_dump(mode="python", exclude_unset=True)
    cleaned = walk(raw, "")
    try:
        validated = type(model).model_validate(cleaned)
        data = validated.model_dump(mode="json", exclude_unset=True).get("evidence")
        usable = data is not None
    except ValidationError:
        data, usable = None, False
    for path in rejected:
        emit(
            "guardrail.ungrounded",
            {"field": path, "reason": "Value not found in visible source text"},
        )
    return GroundingResult(data=data, checked=checked, rejected=rejected, usable=usable)
