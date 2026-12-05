"""JSON completions on NVIDIA NIM with per-model pacing, fallback routes, and accounting.

Each role (reason/fast) has an ordered route list: NIM primary, NIM backup, then
OpenAI as a last resort. NIM rate limits are per model, so a 429 cools that model
down and the next route serves the request.
"""

import json
import random
import time
from dataclasses import dataclass, field
from functools import lru_cache
from threading import Lock
from typing import Literal

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from pydantic import BaseModel, ValidationError

from disputedesk.config import Settings, get_settings
from disputedesk.events import emit
from disputedesk.security.limits import BudgetExceeded, RunBudget, current_budget, use_budget
from disputedesk.security.pii import mask

MAX_ROUTE_FAILURES = 3  # transient 5xx/timeouts before a route is skipped for this call
MAX_RATE_LIMIT_WAIT = 300.0  # seconds one call may wait when every route is cooling down

# Adapted from https://developers.openai.com/api/docs/pricing — USD per 1M tokens
# (input, output), standard tier, checked 2026-12-04; used for the per-run cost cap.
OPENAI_PRICES = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
}
MOST_EXPENSIVE = (10.00, 50.00)


@dataclass(frozen=True)
class Route:
    provider: Literal["nim", "openai"]
    model: str
    thinking: bool


@dataclass
class ModelGate:
    """Process-wide, thread-safe pacing and 429 cool-down state per model."""

    rpm: int
    clock: object = time.monotonic
    next_free: dict[str, float] = field(default_factory=dict)
    cooling_until: dict[str, float] = field(default_factory=dict)
    strikes: dict[str, int] = field(default_factory=dict)
    unavailable: set[str] = field(default_factory=set)
    _lock: Lock = field(default_factory=Lock, repr=False)

    def wait_time(self, model: str) -> float:
        with self._lock:
            now = self.clock()
            return max(self.next_free.get(model, now), self.cooling_until.get(model, now)) - now

    def cooling(self, model: str) -> bool:
        with self._lock:
            return self.cooling_until.get(model, float("-inf")) > self.clock()

    def reserve(self, model: str) -> None:
        with self._lock:
            now = self.clock()
            self.next_free[model] = max(now, self.next_free.get(model, now)) + 60 / self.rpm

    def rate_limited(self, model: str, retry_after: float | None) -> None:
        with self._lock:
            self.strikes[model] = self.strikes.get(model, 0) + 1
            backoff = min(120.0, 15.0 * 2 ** (self.strikes[model] - 1))
            delay = retry_after if retry_after is not None else backoff
            self.cooling_until[model] = self.clock() + delay + random.uniform(0, 2)

    def succeeded(self, model: str) -> None:
        with self._lock:
            self.strikes.pop(model, None)

    def retire(self, model: str) -> None:
        with self._lock:
            self.unavailable.add(model)

    def reason(self, model: str) -> str:
        with self._lock:
            if model in self.unavailable:
                return "model_unavailable"
            return "rate_limited" if self.strikes.get(model) else "repeated_failures"


class LLMOutputError(RuntimeError):
    """The model failed to return schema-valid JSON after one repair."""


class LLMRequestError(RuntimeError):
    """A safe request error that never includes provider bodies or credentials."""


def failure_reason(error: Exception) -> str:
    """Trace label separating bad model JSON from provider outages/rate limits."""
    if isinstance(error, LLMOutputError):
        return "model output invalid"
    return "model provider unavailable or rate limited"


def _retryable(error: Exception) -> bool:
    if isinstance(error, (APIConnectionError, APITimeoutError)):
        return True
    return isinstance(error, APIStatusError) and (
        error.status_code == 429 or error.status_code >= 500
    )


class LLMClient:
    """OpenAI SDK clients for NIM (primary) and OpenAI (optional last-resort fallback)."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        if not self.settings.nvidia_api_key.get_secret_value():
            raise LLMRequestError("NVIDIA_API_KEY is missing; set it in the environment or .env")
        self.client = OpenAI(
            api_key=self.settings.nvidia_api_key.get_secret_value(),
            base_url=self.settings.nvidia_base_url,
            default_headers={"Accept-Encoding": "gzip"},
            timeout=180,
            max_retries=0,  # Count physical requests here, including failed attempts.
        )
        self.openai: OpenAI | None = None
        openai_key = self.settings.openai_api_key.get_secret_value()
        if self.settings.openai_fallback == "on" and openai_key:
            self.openai = OpenAI(
                api_key=openai_key,
                default_headers={"Accept-Encoding": "gzip"},
                timeout=180,
                max_retries=0,
            )
        self.gate = ModelGate(self.settings.nim_rpm)

    def close(self) -> None:
        self.client.close()
        if self.openai is not None:
            self.openai.close()

    def complete_json[T: BaseModel](
        self,
        kind: Literal["reason", "fast"],
        system: str,
        user: str,
        schema: type[T],
        max_tokens: int,
    ) -> T:
        """Validate one JSON object, with exactly one repair request if needed."""
        if kind not in {"reason", "fast"} or max_tokens <= 0:
            raise ValueError("Expected kind reason|fast and positive max_tokens")
        budget = current_budget.get()
        if budget is None:
            with use_budget(RunBudget.from_settings(self.settings)):
                return self.complete_json(kind, system, user, schema, max_tokens)
        messages = [
            {
                "role": "system",
                "content": mask(
                    system
                    + "\nReturn only a JSON object matching this JSON schema:\n"
                    + json.dumps(schema.model_json_schema())
                ),
            },
            {"role": "user", "content": mask(user)},
        ]
        for repair in range(2):
            content, _ = self._request(kind, messages, schema.__name__, max_tokens, budget)
            try:
                start, end = content.find("{"), content.rfind("}")
                if start < 0 or end < start:
                    raise ValueError("No JSON object found")
                return schema.model_validate_json(content[start : end + 1])
            except (ValidationError, ValueError) as error:
                if repair:
                    raise LLMOutputError("Model JSON failed validation after one repair") from None
                details = (
                    json.dumps(error.errors(include_input=False, include_url=False), default=str)
                    if isinstance(error, ValidationError)
                    else str(error)
                )
                messages.extend(
                    [
                        {"role": "assistant", "content": mask(content)},
                        {
                            "role": "user",
                            "content": mask(
                                "Repair the JSON to match the schema. Validation error: " + details
                            ),
                        },
                    ]
                )
        raise AssertionError("Unreachable")

    def _routes(self, kind: str) -> list[Route]:
        """Ordered providers for a role: NIM primary, NIM backup, then OpenAI (if enabled)."""
        settings = self.settings
        if kind == "reason":
            routes = [
                Route("nim", settings.model_reason, thinking=True),
                Route("nim", settings.model_fallback, thinking=True),
            ]
            paid = settings.openai_model_reason
        else:
            routes = [
                Route("nim", settings.model_fast, thinking=False),
                Route("nim", settings.model_fast_fallback, thinking=False),
            ]
            paid = settings.openai_model_fast
        if self.openai is not None:
            routes.append(Route("openai", paid, thinking=kind == "reason"))
        unique: list[Route] = []
        for route in routes:
            if route not in unique:
                unique.append(route)
        return unique

    def _pick(self, routes: list[Route], failures: dict[Route, int]) -> tuple[Route, float]:
        """First usable route not cooling down after a 429 (waiting out its pacing);
        if every route is cooling down, the one that frees up soonest."""
        usable = [
            r
            for r in routes
            if r.model not in self.gate.unavailable and failures.get(r, 0) < MAX_ROUTE_FAILURES
        ]
        if not usable:
            raise LLMRequestError("Every model route failed")
        for route in usable:
            if not self.gate.cooling(route.model):
                return route, self.gate.wait_time(route.model)
        soonest = min(usable, key=lambda r: self.gate.wait_time(r.model))
        return soonest, self.gate.wait_time(soonest.model)

    def _send(self, route: Route, messages: list[dict[str, str]], max_tokens: int, timeout: float):
        if route.provider == "openai":
            # OpenAI reasoning models reject temperature/max_tokens; JSON mode needs "JSON"
            # in the prompt, which complete_json always includes.
            return self.openai.chat.completions.create(
                model=route.model,
                messages=messages,
                max_completion_tokens=max_tokens,
                reasoning_effort="medium" if route.thinking else "none",
                response_format={"type": "json_object"},
                timeout=timeout,
            )
        options = {}
        if not route.thinking:
            options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
        return self.client.chat.completions.create(
            model=route.model,
            messages=messages,
            temperature=0,
            max_tokens=max_tokens,
            timeout=timeout,
            **options,
        )

    def _request(
        self,
        kind: str,
        messages: list[dict[str, str]],
        purpose: str,
        max_tokens: int,
        budget: RunBudget,
    ) -> tuple[str, str]:
        """Pace each model, rotate away from rate-limited or unavailable models, and account.

        HTTP 429 cools that model down and moves to the next route without spending the
        run's call budget; 5xx/timeouts back off and count; 404/410 retire the model.
        """
        routes = self._routes(kind)
        failures: dict[Route, int] = {}
        waited = 0.0
        previous: Route | None = None
        while True:
            budget.check()
            route, wait = self._pick(routes, failures)
            if wait > 0:
                if waited + wait > MAX_RATE_LIMIT_WAIT or wait >= budget.remaining_seconds:
                    raise LLMRequestError("NIM request failed (rate limited on every route)")
                time.sleep(wait)
                waited += wait
                continue
            if route != routes[0] and route != previous:
                emit(
                    "llm.fallback",
                    {
                        "from_model": routes[0].model,
                        "model": route.model,
                        "provider": route.provider,
                        "kind": kind,
                        "purpose": purpose,
                        "reason": self.gate.reason(routes[0].model),
                    },
                )
            previous = route
            self.gate.reserve(route.model)
            budget.start_call()
            started = time.monotonic()
            response = None
            error_name = None
            status = None
            retry_after = None
            try:
                response = self._send(
                    route,
                    messages,
                    min(max_tokens, budget.max_tokens - budget.tokens),
                    min(180, budget.remaining_seconds),
                )
            except (APIStatusError, APIConnectionError) as error:
                error_name = type(error).__name__
                status = error.status_code if isinstance(error, APIStatusError) else None
                retry_after = _retry_after(error)
            latency = time.monotonic() - started
            usage = response.usage if response is not None else None
            prompt = usage.prompt_tokens if usage is not None else 0
            completion = usage.completion_tokens if usage is not None else 0
            cost = _cost(route, prompt, completion)
            emit(
                "llm.call",
                {
                    "model": route.model,
                    "provider": route.provider,
                    "kind": kind,
                    "purpose": purpose,
                    "prompt_tokens": prompt,
                    "completion_tokens": completion,
                    "latency_seconds": latency,
                    "cost_usd": cost,
                    "error": error_name,
                    "rate_limited": status == 429,
                    "usage_known": usage is not None,
                },
            )
            if status == 429:
                budget.record_rate_limited()
                self.gate.rate_limited(route.model, retry_after)
                continue
            budget.record_call(prompt, completion, latency, cost)
            if response is not None:
                self.gate.succeeded(route.model)
                content = response.choices[0].message.content if response.choices else ""
                return content or "", route.model
            if status in {404, 410}:
                self.gate.retire(route.model)
                continue
            if status is not None and status < 500:
                # Authentication/bad-request errors are not transient; never loop on them.
                raise LLMRequestError(f"NIM request failed ({error_name})") from None
            failures[route] = failures.get(route, 0) + 1
            delay = 2 ** (failures[route] - 1)
            if delay >= budget.remaining_seconds:
                raise BudgetExceeded("Retry would exceed run wall-time limit")
            time.sleep(delay)


def _retry_after(error: Exception) -> float | None:
    response = getattr(error, "response", None)
    value = response.headers.get("retry-after") if response is not None else None
    try:
        return float(value) if value else None
    except ValueError:
        return None


def _cost(route: Route, prompt_tokens: int, completion_tokens: int) -> float:
    """Paid-provider spend; NIM's hosted trial endpoints are free to this project."""
    if route.provider != "openai":
        return 0.0
    price_in, price_out = OPENAI_PRICES.get(route.model, MOST_EXPENSIVE)
    return (prompt_tokens * price_in + completion_tokens * price_out) / 1_000_000


@lru_cache
def get_client() -> LLMClient:
    """Share a single lazy NIM client in the process."""
    return LLMClient()


def complete_json[T: BaseModel](
    kind: Literal["reason", "fast"],
    system: str,
    user: str,
    schema: type[T],
    max_tokens: int,
) -> T:
    """Public completion API; call through asyncio.to_thread from async graph nodes."""
    return get_client().complete_json(kind, system, user, schema, max_tokens)
