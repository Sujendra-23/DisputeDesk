"""Offline LLM unit tests; all model responses and failures here are explicit fakes."""

from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from openai import APIStatusError, APITimeoutError
from pydantic import BaseModel

from disputedesk.config import Settings
from disputedesk.events import EventBuffer, current_events
from disputedesk.llm import LLMClient, LLMOutputError, LLMRequestError
from disputedesk.security.limits import BudgetExceeded, RunBudget, use_budget


class Answer(BaseModel):
    """Synthetic unit-test response schema."""

    value: int


def fake_response(text: str, prompt: int = 10, completion: int = 5) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion),
    )


def fake_error(status: int) -> APIStatusError:
    response = httpx.Response(status, request=httpx.Request("POST", "https://unit.test/v1"))
    return APIStatusError("unit-test provider failure", response=response, body=None)


@pytest.fixture
def nim(monkeypatch: pytest.MonkeyPatch):
    """Create an SDK client with a fake key and replace its entire request method."""
    settings = Settings(_env_file=None, nvidia_api_key="fake-unit-test-key")
    client = LLMClient(settings)
    request = Mock(return_value=fake_response('{"value": 1}'))
    monkeypatch.setattr(client.client.chat.completions, "create", request)
    sleep = Mock()
    monkeypatch.setattr("disputedesk.llm.time.sleep", sleep)
    events = EventBuffer()
    token = current_events.set(events)
    try:
        yield client, request, events, sleep
    finally:
        current_events.reset(token)
        client.close()


def test_modes_sdk_configuration_and_usage(nim) -> None:
    client, request, events, _ = nim
    assert client.client.max_retries == 0
    assert client.client.timeout == 180
    assert client.client.default_headers["Accept-Encoding"] == "gzip"
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "system", "question", Answer, 100).value == 1
        assert client.complete_json("fast", "system", "question", Answer, 100).value == 1
    reason, fast = [call.kwargs for call in request.call_args_list]
    assert reason["model"] == client.settings.model_reason
    assert "extra_body" not in reason
    assert fast["model"] == client.settings.model_fast
    assert fast["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
    assert reason["temperature"] == fast["temperature"] == 0
    assert (budget.calls, budget.prompt_tokens, budget.completion_tokens) == (2, 20, 10)
    assert [e.type for e in events.events] == ["llm.call", "llm.call"]
    assert all(e.payload["usage_known"] for e in events.events)


def test_mask_all_inputs_and_do_not_log_content(nim) -> None:
    client, request, events, _ = nim
    client.complete_json("fast", "card 4111111111111111", '{"cvv":"123"}', Answer, 100)
    sent = str(request.call_args.kwargs["messages"])
    assert "4111111111111111" not in sent
    assert "123" not in sent
    assert "•••• 1111" in sent
    assert "messages" not in events.events[0].payload


def test_outermost_json_and_one_repair(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = [
        fake_response('```json\n{"value":"invalid"}\n```'),
        fake_response('Result: {"value":2}'),
    ]
    assert client.complete_json("reason", "s", "u", Answer, 100).value == 2
    assert request.call_count == 2
    repair = request.call_args.kwargs["messages"][-1]["content"]
    assert "Validation error" in repair and "value" in repair


def test_repair_masks_model_echo_and_stops_after_second_invalid_response(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = [
        fake_response("card 4111111111111111; no JSON"),
        fake_response('{"wrong":true}'),
    ]
    with pytest.raises(LLMOutputError):
        client.complete_json("fast", "s", "u", Answer, 100)
    assert request.call_count == 2
    assert "4111111111111111" not in str(request.call_args.kwargs["messages"])


def test_retry_backoff_fallback_and_physical_call_count(nim) -> None:
    client, request, events, sleep = nim
    request.side_effect = [fake_error(429), fake_error(503), fake_response('{"value":3}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "s", "u", Answer, 100).value == 3
    assert budget.calls == 3
    models = [call.kwargs["model"] for call in request.call_args_list]
    assert models == [client.settings.model_reason] * 2 + [client.settings.model_fallback]
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2]
    assert [e.type for e in events.events].count("llm.fallback") == 1
    assert [e.type for e in events.events].count("llm.call") == 3
    assert events.events[0].payload["usage_known"] is False


def test_fast_retries_three_times_without_reason_fallback(nim) -> None:
    client, request, events, sleep = nim
    request.side_effect = fake_error(500)
    with pytest.raises(LLMRequestError):
        client.complete_json("fast", "s", "u", Answer, 100)
    assert request.call_count == 4
    assert [call.args[0] for call in sleep.call_args_list] == [1, 2, 4]
    assert all(e.type == "llm.call" for e in events.events)


@pytest.mark.parametrize("status", [404, 410])
def test_unavailable_reason_model_falls_back_immediately(nim, status: int) -> None:
    client, request, events, sleep = nim
    request.side_effect = [fake_error(status), fake_response('{"value":7}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "s", "u", Answer, 100).value == 7
    assert budget.calls == 2
    assert [call.kwargs["model"] for call in request.call_args_list] == [
        client.settings.model_reason,
        client.settings.model_fallback,
    ]
    assert all("extra_body" not in call.kwargs for call in request.call_args_list)
    assert [event.type for event in events.events] == ["llm.call", "llm.fallback", "llm.call"]
    assert events.events[1].payload["reason"] == "model_unavailable"
    sleep.assert_not_called()


@pytest.mark.parametrize("kind", ["reason", "fast"])
def test_unavailable_fallback_or_fast_model_stops_without_looping(nim, kind: str) -> None:
    client, request, events, sleep = nim
    request.side_effect = fake_error(404)
    with pytest.raises(LLMRequestError):
        client.complete_json(kind, "s", "u", Answer, 100)
    assert request.call_count == (2 if kind == "reason" else 1)
    assert sum(event.type == "llm.fallback" for event in events.events) == (
        1 if kind == "reason" else 0
    )
    sleep.assert_not_called()


def test_timeout_retried_but_authentication_failure_is_not(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = [
        APITimeoutError(request=httpx.Request("POST", "https://unit.test")),
        fake_response('{"value":4}'),
    ]
    assert client.complete_json("reason", "s", "u", Answer, 100).value == 4
    request.reset_mock(side_effect=True)
    request.side_effect = fake_error(401)
    with pytest.raises(LLMRequestError):
        client.complete_json("reason", "s", "u", Answer, 100)
    assert request.call_count == 1


def test_retries_respect_call_cap(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = fake_error(500)
    with use_budget(RunBudget(max_llm_calls=1)):
        with pytest.raises(BudgetExceeded):
            client.complete_json("reason", "s", "u", Answer, 100)
    assert request.call_count == 1


def test_usage_overrun_is_logged_before_raising(nim) -> None:
    client, request, events, _ = nim
    with use_budget(RunBudget(max_tokens=14)) as budget:
        with pytest.raises(BudgetExceeded):
            client.complete_json("fast", "s", "u", Answer, 100)
    assert budget.tokens == 15
    assert request.call_args.kwargs["max_tokens"] == 14
    assert events.events[0].payload["completion_tokens"] == 5


def test_retry_cannot_outlive_wall_time(nim) -> None:
    client, request, _, sleep = nim
    request.side_effect = fake_error(503)
    with use_budget(RunBudget(max_seconds=0.5)):
        with pytest.raises(BudgetExceeded, match="wall-time"):
            client.complete_json("reason", "s", "u", Answer, 100)
    sleep.assert_not_called()
