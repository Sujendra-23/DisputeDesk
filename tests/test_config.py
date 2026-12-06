"""Settings tests use explicit environment values and never read local secrets."""

import pytest
from pydantic import ValidationError

from disputedesk.config import Settings


def test_guardrail_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GUARDRAILS", "off")
    monkeypatch.setenv("EVAL_MODE", "0")
    with pytest.raises(ValidationError, match="requires EVAL_MODE=1"):
        Settings(_env_file=None)
    monkeypatch.setenv("EVAL_MODE", "1")
    assert Settings(_env_file=None).eval_mode == 1


def test_self_correction_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GUARDRAILS", raising=False)
    monkeypatch.setenv("SELF_CORRECTION", "off")
    monkeypatch.setenv("EVAL_MODE", "0")
    with pytest.raises(ValidationError, match="SELF_CORRECTION=off requires EVAL_MODE=1"):
        Settings(_env_file=None)
    monkeypatch.setenv("EVAL_MODE", "1")
    assert Settings(_env_file=None).self_correction == "off"
    monkeypatch.delenv("SELF_CORRECTION")
    monkeypatch.setenv("EVAL_MODE", "0")
    assert Settings(_env_file=None).self_correction == "on"


def test_secrets_hidden_and_defaults() -> None:
    settings = Settings(_env_file=None, nvidia_api_key="unit-test-only-secret")
    assert "unit-test-only-secret" not in repr(settings)
    assert settings.model_reason == "nvidia/nemotron-3-ultra-550b-a55b"
    assert settings.max_tokens_per_run == 400000


def test_environment_overrides_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    env = tmp_path / "sample.env"
    env.write_text("MAX_REPLANS=5\nNVIDIA_API_KEY=fake-file-key\n")
    monkeypatch.setenv("MAX_REPLANS", "7")
    assert Settings(_env_file=env).max_replans == 7


@pytest.mark.parametrize(
    "values", [{"max_run_seconds": 0}, {"eval_mode": "true"}, {"guardrails": "invalid"}]
)
def test_invalid_settings(values: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **values)
