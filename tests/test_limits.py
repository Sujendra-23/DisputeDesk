"""Deterministic unit tests using fake clocks, never real sleeps or LLMs."""

from concurrent.futures import ThreadPoolExecutor

import pytest

from disputedesk.security.limits import (
    BudgetExceeded,
    RunBudget,
    RunRateLimiter,
    current_budget,
    use_budget,
)


def test_calls_and_token_usage() -> None:
    budget = RunBudget(max_llm_calls=2, max_tokens=100)
    budget.start_call()
    budget.record_call(10, 20, 0.5)
    budget.start_call()
    budget.record_call(5, 10, 0.2)
    assert (budget.calls, budget.prompt_tokens, budget.completion_tokens) == (2, 15, 30)
    assert budget.latency_seconds == pytest.approx(0.7)
    assert len(budget.call_records) == 2
    with pytest.raises(BudgetExceeded, match="LLM-call"):
        budget.start_call()


def test_token_overrun_is_recorded_and_blocks_work() -> None:
    budget = RunBudget(max_tokens=10)
    budget.start_call()
    with pytest.raises(BudgetExceeded, match="token"):
        budget.record_call(8, 3, 0.1)
    assert budget.tokens == 11
    with pytest.raises(BudgetExceeded):
        budget.start_call()


def test_wall_time_and_browser_steps() -> None:
    now = [0.0]
    budget = RunBudget(max_seconds=10, max_browser_actions_per_step=1, clock=lambda: now[0])
    budget.browser_action("step1")
    with pytest.raises(BudgetExceeded, match="Browser-action"):
        budget.browser_action("step1")
    budget.browser_action("step2")
    now[0] = 10
    with pytest.raises(BudgetExceeded, match="wall-time"):
        budget.start_call()
    with pytest.raises(BudgetExceeded):
        budget.browser_action("step3")


def test_nested_context_restored_after_failure() -> None:
    assert current_budget.get() is None
    with use_budget(RunBudget()) as outer:
        with pytest.raises(RuntimeError):
            with use_budget(RunBudget()) as inner:
                assert current_budget.get() is inner
                raise RuntimeError("synthetic failure")
        assert current_budget.get() is outer
    assert current_budget.get() is None


def test_rate_limit_refill_and_capacity() -> None:
    now = [0.0]
    limiter = RunRateLimiter(2, clock=lambda: now[0])
    assert limiter.allow() and limiter.allow()
    assert not limiter.allow()
    now[0] = 29
    assert not limiter.allow()
    now[0] = 30
    assert limiter.allow()
    assert not limiter.allow()
    now[0] = 1000
    assert limiter.allow() and limiter.allow()
    assert not limiter.allow()


def test_concurrent_admission_is_atomic() -> None:
    limiter = RunRateLimiter(6, clock=lambda: 0)
    with ThreadPoolExecutor(max_workers=10) as executor:
        assert sum(executor.map(lambda _: limiter.allow(), range(30))) == 6


@pytest.mark.parametrize("values", [{"max_tokens": 0}, {"max_seconds": -1}])
def test_invalid_caps_rejected(values: dict) -> None:
    with pytest.raises(ValueError):
        RunBudget(**values)
