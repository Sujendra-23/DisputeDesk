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

ULTRA = "nvidia/nemotron-3-ultra-550b-a55b"
SUPER = "nvidia/nemotron-3.5-super-vl-120b-a12b"


class Answer(BaseModel):
    """Synthetic unit-test response schema."""

    value: int


class FakeClock:
    """Fake monotonic clock; the patched time.sleep advances it instead of blocking."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def fake_response(text: str, prompt: int = 10, completion: int = 5) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=prompt, completion_tokens=completion),
    )


def fake_error(status: int, headers: dict | None = None) -> APIStatusError:
    response = httpx.Response(
        status, headers=headers or {}, request=httpx.Request("POST", "https://unit.test/v1")
    )
    return APIStatusError("unit-test provider failure", response=response, body=None)


def make_client(monkeypatch: pytest.MonkeyPatch, **overrides):
    settings = Settings(_env_file=None, nvidia_api_key="fake-unit-test-key", **overrides)
    client = LLMClient(settings)
    nim = Mock(return_value=fake_response('{"value": 1}'))
    monkeypatch.setattr(client.client.chat.completions, "create", nim)
    paid = None
    if client.openai is not None:
        paid = Mock(return_value=fake_response('{"value": 9}', prompt=1000, completion=200))
        monkeypatch.setattr(client.openai.chat.completions, "create", paid)
    clock = FakeClock()
    client.gate.clock = clock
    monkeypatch.setattr("disputedesk.llm.time.sleep", clock.sleep)
    monkeypatch.setattr("disputedesk.llm.random.uniform", lambda low, high: 0.0)  # No jitter.
    return client, nim, paid, clock


@pytest.fixture
def events():
    buffer = EventBuffer()
    token = current_events.set(buffer)
    try:
        yield buffer
    finally:
        current_events.reset(token)


@pytest.fixture
def nim(monkeypatch: pytest.MonkeyPatch, events):
    """NIM only (no OpenAI key): returns client, NIM request mock, events, fake clock."""
    client, request, _, clock = make_client(monkeypatch)
    try:
        yield client, request, events, clock
    finally:
        client.close()


def models(request: Mock) -> list[str]:
    return [call.kwargs["model"] for call in request.call_args_list]


def test_modes_sdk_configuration_and_usage(nim) -> None:
    client, request, events, clock = nim
    assert client.client.max_retries == 0
    assert client.client.timeout == 180
    assert client.client.default_headers["Accept-Encoding"] == "gzip"
    assert client.openai is None  # No OpenAI key: NIM-only routes.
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
    # Same model twice: the second call waits out the per-model pace instead of switching.
    assert clock.sleeps == [pytest.approx(60 / client.settings.nim_rpm)]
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


def test_rate_limit_moves_to_backup_model_without_spending_call_budget(nim) -> None:
    client, request, events, clock = nim
    request.side_effect = [fake_error(429), fake_response('{"value":3}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("fast", "s", "u", Answer, 100).value == 3
    assert models(request) == [ULTRA, SUPER]
    assert all(
        call.kwargs["extra_body"] == {"chat_template_kwargs": {"enable_thinking": False}}
        for call in request.call_args_list
    )
    assert (budget.calls, budget.rate_limited) == (1, 1)
    assert clock.sleeps == []  # Backup was ready: no waiting.
    fallback = next(e for e in events.events if e.type == "llm.fallback")
    assert fallback.payload["reason"] == "rate_limited"
    assert events.events[0].payload["rate_limited"] is True
    assert client.gate.cooling(ULTRA) and not client.gate.cooling(SUPER)


def test_cooled_down_model_is_skipped_by_later_calls(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = [fake_error(429), fake_response('{"value":1}')]
    client.complete_json("reason", "s", "u", Answer, 100)
    request.side_effect = None
    client.complete_json("reason", "s", "u", Answer, 100)
    assert models(request) == [ULTRA, SUPER, SUPER]


def test_every_route_rate_limited_waits_retry_after_then_succeeds(nim) -> None:
    client, request, _, clock = nim
    limited = fake_error(429, {"retry-after": "7"})
    request.side_effect = [limited, limited, fake_response('{"value":5}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "s", "u", Answer, 100).value == 5
    assert models(request) == [ULTRA, SUPER, ULTRA]
    assert clock.sleeps == [7]
    assert (budget.calls, budget.rate_limited) == (1, 2)


def test_persistent_rate_limits_give_up_after_bounded_wait(nim) -> None:
    client, request, _, clock = nim
    request.side_effect = fake_error(429)
    with use_budget(RunBudget()) as budget:
        with pytest.raises(LLMRequestError, match="rate limited"):
            client.complete_json("fast", "s", "u", Answer, 100)
    assert sum(clock.sleeps) <= 300
    assert budget.calls == 0 and budget.rate_limited == request.call_count


def test_openai_is_last_resort_with_its_own_parameters_and_cost(monkeypatch, events) -> None:
    client, nim_request, paid, _ = make_client(monkeypatch, openai_api_key="fake-openai-key")
    nim_request.side_effect = fake_error(429)
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("fast", "JSON please", "u", Answer, 100).value == 9
        assert client.complete_json("reason", "JSON please", "u", Answer, 100).value == 9
    assert models(nim_request) == [ULTRA, SUPER]
    fast, reason = [call.kwargs for call in paid.call_args_list]
    assert fast["model"] == "gpt-6-luna" and reason["model"] == "gpt-6.1-terra"
    assert fast["reasoning_effort"] == "none" and reason["reasoning_effort"] == "medium"
    assert fast["max_completion_tokens"] == 100
    assert fast["response_format"] == {"type": "json_object"}
    assert "temperature" not in fast and "max_tokens" not in fast
    # Luna 1000 in / 200 out + Terra 1000 in / 200 out, at the configured prices.
    expected = (1000 * 0.10 + 200 * 0.50 + 1000 * 1.00 + 200 * 5.00) / 1_000_000
    assert budget.cost_usd == pytest.approx(expected)
    providers = [e.payload["provider"] for e in events.events if e.type == "llm.call"]
    assert providers == ["nim", "nim", "openai", "openai"]
    client.close()


def test_openai_fallback_can_be_disabled(monkeypatch) -> None:
    client, _, paid, _ = make_client(
        monkeypatch, openai_api_key="fake-openai-key", openai_fallback="off"
    )
    assert client.openai is None and paid is None
    assert [r.provider for r in client._routes("fast")] == ["nim", "nim"]
    client.close()


def test_paid_cost_cap_stops_the_run(monkeypatch, events) -> None:
    client, nim_request, _, _ = make_client(monkeypatch, openai_api_key="fake-openai-key")
    nim_request.side_effect = fake_error(429)
    with use_budget(RunBudget(max_cost_usd=0.0001)) as budget:
        with pytest.raises(BudgetExceeded, match="cost"):
            client.complete_json("reason", "JSON please", "u", Answer, 100)
    assert budget.cost_usd > 0.0001
    client.close()


def test_server_errors_back_off_then_move_to_backup(nim) -> None:
    client, request, events, clock = nim
    request.side_effect = [fake_error(503)] * 3 + [fake_response('{"value":6}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "s", "u", Answer, 100).value == 6
    assert models(request) == [ULTRA] * 3 + [SUPER]
    assert budget.calls == 4  # Answered errors cost a call; only 429s are refunded.
    backoffs = [s for s in clock.sleeps if isinstance(s, int)]  # Pacing waits are floats.
    assert backoffs == [1, 2, 4]
    fallback = next(e for e in events.events if e.type == "llm.fallback")
    assert fallback.payload["reason"] == "repeated_failures"


def test_server_errors_on_every_route_raise(nim) -> None:
    client, request, _, _ = nim
    request.side_effect = fake_error(500)
    with pytest.raises(LLMRequestError):
        client.complete_json("fast", "s", "u", Answer, 100)
    assert request.call_count == 6  # Three attempts on each NIM route.


@pytest.mark.parametrize("status", [404, 410])
def test_unavailable_model_is_retired_immediately(nim, status: int) -> None:
    client, request, events, clock = nim
    request.side_effect = [fake_error(status), fake_response('{"value":7}')]
    with use_budget(RunBudget()) as budget:
        assert client.complete_json("reason", "s", "u", Answer, 100).value == 7
    assert budget.calls == 2
    assert models(request) == [ULTRA, SUPER]
    assert all("extra_body" not in call.kwargs for call in request.call_args_list)
    assert [event.type for event in events.events] == ["llm.call", "llm.fallback", "llm.call"]
    assert events.events[1].payload["reason"] == "model_unavailable"
    assert clock.sleeps == []


def test_every_model_unavailable_stops_without_looping(nim) -> None:
    client, request, _, clock = nim
    request.side_effect = fake_error(404)
    with pytest.raises(LLMRequestError):
        client.complete_json("reason", "s", "u", Answer, 100)
    assert request.call_count == 2
    assert clock.sleeps == []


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
    client, request, _, clock = nim
    request.side_effect = fake_error(503)
    with use_budget(RunBudget(max_seconds=0.5)):
        with pytest.raises(BudgetExceeded, match="wall-time"):
            client.complete_json("reason", "s", "u", Answer, 100)
    assert clock.sleeps == []
