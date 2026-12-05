"""Offline CLI tests use synthetic settings failures and fake service errors."""

from unittest.mock import Mock

import pytest

from disputedesk.cli import main
from disputedesk.config import Settings


def test_settings_validation_prints_fields_without_input_values(monkeypatch, capsys) -> None:
    def invalid_settings() -> None:
        Settings(_env_file=None, max_run_seconds="do-not-print-this-input")

    monkeypatch.setattr("sys.argv", ["disputedesk", "llm-smoke"])
    monkeypatch.setattr("disputedesk.cli.llm_smoke", invalid_settings)
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 1
    stderr = capsys.readouterr().err
    assert "max_run_seconds" in stderr
    assert "Input should be a valid number" in stderr
    assert "do-not-print-this-input" not in stderr
    assert "input_value" not in stderr


def test_guardrail_configuration_message_is_visible(monkeypatch, capsys) -> None:
    def invalid_settings() -> None:
        Settings(_env_file=None, guardrails="off", eval_mode=0)

    monkeypatch.setattr("sys.argv", ["disputedesk", "llm-smoke"])
    monkeypatch.setattr("disputedesk.cli.llm_smoke", invalid_settings)
    with pytest.raises(SystemExit):
        main()
    assert "GUARDRAILS=off requires EVAL_MODE=1" in capsys.readouterr().err


def test_provider_error_body_stays_hidden(monkeypatch, capsys) -> None:
    monkeypatch.setattr("sys.argv", ["disputedesk", "llm-smoke"])
    monkeypatch.setattr(
        "disputedesk.cli.llm_smoke",
        Mock(side_effect=RuntimeError("secret-provider-body")),
    )
    with pytest.raises(SystemExit):
        main()
    stderr = capsys.readouterr().err
    assert "RuntimeError" in stderr
    assert "secret-provider-body" not in stderr
