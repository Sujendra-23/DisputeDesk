"""Mask Luhn-valid card numbers, labeled CVVs, and SSNs before external use."""

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from urllib.parse import quote, quote_plus

_secrets: ContextVar[tuple[str, ...]] = ContextVar("redacted_credentials", default=())


@contextmanager
def protect_credentials(values: list[str]) -> Iterator[None]:
    """Scope credential redaction across async tasks and copied worker contexts."""
    variants = set(_secrets.get())
    for value in values:
        if value:
            variants.update((value, quote(value, safe=""), quote_plus(value)))
    token = _secrets.set(tuple(sorted(variants, key=len, reverse=True)))
    try:
        yield
    finally:
        _secrets.reset(token)


def contains_credential(text: str) -> bool:
    return any(value in text for value in _secrets.get())


_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?![ -]?\d)")
_SSN = re.compile(r"(?<!\d)\d{3}[- ]\d{2}[- ]\d{4}(?!\d)")
_LABELED_SSN = re.compile(
    r"(?i)(\b(?:ssn|social security(?: number)?)[\"']?\s*[:=#-]?\s*[\"']?)\d{9}\b"
)
_CVV = re.compile(r"(?i)(\b(?:cvv2?|cvc2?|cid|security code)[\"']?\s*[:=#-]?\s*[\"']?)\d{3,4}\b")
_SENSITIVE_KEYS = {"cvv", "cvv2", "cvc", "cvc2", "cid", "security_code", "ssn"}


def luhn_valid(number: str) -> bool:
    """Validate a 13–19 digit primary account number using the Luhn checksum."""
    digits = re.sub(r"[ -]", "", number)
    if not digits.isascii() or not digits.isdigit() or not 13 <= len(digits) <= 19:
        return False
    total = 0
    for index, character in enumerate(reversed(digits)):
        value = int(character)
        if index % 2:
            value *= 2
            value = value - 9 if value > 9 else value
        total += value
    return total % 10 == 0


def mask(text: str) -> str:
    """Keep card last4 and redact contextual CVVs and formatted/labeled SSNs."""
    for value in _secrets.get():
        text = text.replace(value, "[CREDENTIAL REDACTED]")
    text = _SSN.sub("[SSN REDACTED]", text)
    text = _LABELED_SSN.sub(r"\1[SSN REDACTED]", text)
    text = _CVV.sub(r"\1[CVV REDACTED]", text)
    return _CARD.sub(
        lambda match: (
            "•••• " + re.sub(r"\D", "", match[0])[-4:] if luhn_valid(match[0]) else match[0]
        ),
        text,
    )


def mask_data(value: Any) -> Any:
    """Recursively sanitize JSON-like event data, including numeric PII fields."""
    if isinstance(value, dict):
        return {
            mask(str(key)): "[REDACTED]" if str(key).lower() in _SENSITIVE_KEYS else mask_data(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [mask_data(item) for item in value]
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, int) and not isinstance(value, bool) and luhn_valid(str(value)):
        return mask(str(value))
    return value
