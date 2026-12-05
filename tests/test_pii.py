"""Unit tests with synthetic payment identifiers; no real customer data."""

import pytest

from disputedesk.security.pii import luhn_valid, mask, mask_data


@pytest.mark.parametrize(
    "number",
    [
        "4111111111111111",
        "4111 1111 1111 1111",
        "4111-1111-1111-1111",
        "378282246310005",
        "4222222222222",
        "4000000000000000006",
    ],
)
def test_cards_are_masked(number: str) -> None:
    assert luhn_valid(number)
    assert mask("Card: " + number) == "Card: •••• " + number.replace(" ", "").replace("-", "")[-4:]


@pytest.mark.parametrize(
    "number", ["4111111111111112", "1234", "abc", "４１１１１１１１１１１１１１１１"]
)
def test_invalid_cards_are_not_luhn_valid(number: str) -> None:
    assert not luhn_valid(number)
    assert mask(number) == number


@pytest.mark.parametrize("text", ["CVV: 123", "cvc=1234", "security code 432", '{"cvv":"123"}'])
def test_cvv_patterns(text: str) -> None:
    assert "[CVV REDACTED]" in mask(text)
    assert "123" not in mask(text)


@pytest.mark.parametrize(
    "text", ["123-45-6789", "123 45 6789", "SSN: 123456789", '{"ssn":"123456789"}']
)
def test_ssn_patterns(text: str) -> None:
    assert "[SSN REDACTED]" in mask(text)


def test_nested_numeric_data_and_idempotence() -> None:
    payload = {
        "card": 4111111111111111,
        "nested": [{"cvv": 123, "ssn": "123456789"}],
        "safe": "last4 1111, tracking 1234567890",
    }
    result = mask_data(payload)
    assert result["card"] == "•••• 1111"
    assert result["nested"] == [{"cvv": "[REDACTED]", "ssn": "[REDACTED]"}]
    assert result["safe"] == payload["safe"]
    assert mask_data(result) == result
