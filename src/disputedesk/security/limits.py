"""Always-on per-run budgets and a thread-safe run admission token bucket."""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Lock
from time import monotonic

from disputedesk.config import Settings, get_settings


class BudgetExceeded(RuntimeError):
    """Raised before more work is allowed after a run reaches a resource cap."""


@dataclass
class RunBudget:
    """Count every answered LLM request, including errors and repairs.

    Provider rate-limit rejections (HTTP 429) carry no tokens and no cost, so they
    are counted separately in ``rate_limited`` and bounded by wall time instead.
    """

    max_llm_calls: int = 80
    max_tokens: int = 400_000
    max_seconds: float = 1800
    max_browser_actions_per_step: int = 12
    max_cost_usd: float = 0.50
    clock: Callable[[], float] = field(default=monotonic, repr=False)
    calls: int = field(default=0, init=False)
    prompt_tokens: int = field(default=0, init=False)
    completion_tokens: int = field(default=0, init=False)
    latency_seconds: float = field(default=0, init=False)
    rate_limited: int = field(default=0, init=False)
    cost_usd: float = field(default=0.0, init=False)
    call_records: list[dict] = field(default_factory=list, init=False)
    browser_actions: dict[str, int] = field(default_factory=dict, init=False)
    started_at: float = field(init=False)
    _lock: Lock = field(default_factory=Lock, init=False, repr=False)

    def __post_init__(self) -> None:
        if (
            min(
                self.max_llm_calls,
                self.max_tokens,
                self.max_seconds,
                self.max_browser_actions_per_step,
                self.max_cost_usd,
            )
            <= 0
        ):
            raise ValueError("Budget caps must be positive")
        self.started_at = self.clock()

    @classmethod
    def from_settings(cls, settings: Settings) -> "RunBudget":
        return cls(
            max_llm_calls=settings.max_llm_calls_per_run,
            max_tokens=settings.max_tokens_per_run,
            max_seconds=settings.max_run_seconds,
            max_browser_actions_per_step=settings.max_browser_actions_per_step,
            max_cost_usd=settings.max_openai_usd_per_run,
        )

    @property
    def remaining_seconds(self) -> float:
        return self.max_seconds - (self.clock() - self.started_at)

    @property
    def tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def check(self) -> None:
        """Check elapsed time and consumed tokens; exact token cap stops new work."""
        if self.remaining_seconds <= 0:
            raise BudgetExceeded("Run wall-time limit reached")
        if self.tokens >= self.max_tokens:
            raise BudgetExceeded("Run token limit reached")
        if self.cost_usd >= self.max_cost_usd:
            raise BudgetExceeded("Run paid-provider cost limit reached")

    def start_call(self) -> None:
        with self._lock:
            self.check()
            if self.calls >= self.max_llm_calls:
                raise BudgetExceeded("Run LLM-call limit reached")
            self.calls += 1

    def record_rate_limited(self) -> None:
        """Refund the call slot of a request the provider rejected with HTTP 429."""
        with self._lock:
            self.calls = max(0, self.calls - 1)
            self.rate_limited += 1

    def record_call(
        self, prompt_tokens: int, completion_tokens: int, latency: float, cost_usd: float = 0.0
    ) -> None:
        """Record usage before raising, so even an over-budget response is counted."""
        if min(prompt_tokens, completion_tokens, latency, cost_usd) < 0:
            raise ValueError("Usage cannot be negative")
        with self._lock:
            self.prompt_tokens += prompt_tokens
            self.completion_tokens += completion_tokens
            self.latency_seconds += latency
            self.cost_usd += cost_usd
            self.call_records.append(
                {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "latency_seconds": latency,
                    "cost_usd": cost_usd,
                }
            )
            self.check()

    def browser_action(self, step_id: str) -> None:
        """Consume an action in a named plan step before executing it."""
        with self._lock:
            self.check()
            count = self.browser_actions.get(step_id, 0)
            if count >= self.max_browser_actions_per_step:
                raise BudgetExceeded("Browser-action limit reached for step")
            self.browser_actions[step_id] = count + 1


current_budget: ContextVar[RunBudget | None] = ContextVar("run_budget", default=None)


@contextmanager
def use_budget(budget: RunBudget | None = None) -> Iterator[RunBudget]:
    """Bind a budget to this run and restore the enclosing context on exit."""
    budget = budget if budget is not None else RunBudget.from_settings(get_settings())
    token = current_budget.set(budget)
    try:
        yield budget
    finally:
        current_budget.reset(token)


class RunRateLimiter:
    """Allow a burst of RUNS_PER_MINUTE, refilling continuously over 60 seconds."""

    def __init__(self, runs_per_minute: int, clock: Callable[[], float] = monotonic) -> None:
        if runs_per_minute <= 0:
            raise ValueError("runs_per_minute must be positive")
        self.capacity = runs_per_minute
        self._tokens = float(runs_per_minute)
        self._clock = clock
        self._updated = clock()
        self._lock = Lock()

    def allow(self) -> bool:
        """Atomically consume a token, or deny admission without consuming one."""
        with self._lock:
            now = self._clock()
            elapsed = max(0, now - self._updated)
            self._tokens = min(self.capacity, self._tokens + elapsed * self.capacity / 60)
            self._updated = now
            if self._tokens < 1:
                return False
            self._tokens -= 1
            return True
