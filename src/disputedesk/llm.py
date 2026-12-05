"""NVIDIA NIM JSON completions with validation, retries, fallback, and accounting."""

import json
import time
from functools import lru_cache
from typing import Literal

from openai import APIConnectionError, APIStatusError, APITimeoutError, OpenAI
from pydantic import BaseModel, ValidationError

from disputedesk.config import Settings, get_settings
from disputedesk.events import emit
from disputedesk.security.limits import BudgetExceeded, RunBudget, current_budget, use_budget
from disputedesk.security.pii import mask


class LLMOutputError(RuntimeError):
    """The model failed to return schema-valid JSON after one repair."""


class LLMRequestError(RuntimeError):
    """A safe request error that never includes provider bodies or credentials."""


def _retryable(error: Exception) -> bool:
    if isinstance(error, (APIConnectionError, APITimeoutError)):
        return True
    return isinstance(error, APIStatusError) and (
        error.status_code == 429 or error.status_code >= 500
    )


class LLMClient:
    """One synchronous OpenAI SDK client, used exclusively against NVIDIA NIM."""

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

    def close(self) -> None:
        self.client.close()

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
        model = self.settings.model_reason if kind == "reason" else self.settings.model_fast
        for repair in range(2):
            content, model = self._request(
                kind, model, messages, schema.__name__, max_tokens, budget
            )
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

    def _request(
        self,
        kind: str,
        model: str,
        messages: list[dict[str, str]],
        purpose: str,
        max_tokens: int,
        budget: RunBudget,
    ) -> tuple[str, str]:
        """Retry transient errors; immediately replace an unavailable reason model."""
        failures = 0
        for attempt in range(4):
            budget.start_call()
            started = time.monotonic()
            response = None
            error_name = None
            unavailable = False
            try:
                options = {}
                if kind == "fast":
                    options["extra_body"] = {"chat_template_kwargs": {"enable_thinking": False}}
                response = self.client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=0,
                    max_tokens=min(max_tokens, budget.max_tokens - budget.tokens),
                    timeout=min(180, budget.remaining_seconds),
                    **options,
                )
            except (APIStatusError, APIConnectionError) as error:
                error_name = type(error).__name__
                unavailable = (
                    isinstance(error, APIStatusError)
                    and error.status_code in {404, 410}
                    and kind == "reason"
                    and model != self.settings.model_fallback
                )
                if (not unavailable and not _retryable(error)) or attempt == 3:
                    raise LLMRequestError(f"NIM request failed ({error_name})") from None
            finally:
                latency = time.monotonic() - started
                usage = response.usage if response is not None else None
                prompt = usage.prompt_tokens if usage is not None else 0
                completion = usage.completion_tokens if usage is not None else 0
                emit(
                    "llm.call",
                    {
                        "model": model,
                        "kind": kind,
                        "purpose": purpose,
                        "prompt_tokens": prompt,
                        "completion_tokens": completion,
                        "latency_seconds": latency,
                        "error": error_name,
                        "usage_known": usage is not None,
                    },
                )
                budget.record_call(prompt, completion, latency)
            if response is not None:
                content = response.choices[0].message.content if response.choices else ""
                return content or "", model
            failures += 1
            if (
                kind == "reason"
                and (unavailable or failures >= 2)
                and model != self.settings.model_fallback
            ):
                emit(
                    "llm.fallback",
                    {
                        "from_model": model,
                        "model": self.settings.model_fallback,
                        "kind": kind,
                        "purpose": purpose,
                        "reason": "model_unavailable" if unavailable else "repeated_failures",
                    },
                )
                model = self.settings.model_fallback
            if unavailable:
                continue
            delay = 2**attempt
            if delay >= budget.remaining_seconds:
                raise BudgetExceeded("Retry would exceed run wall-time limit")
            time.sleep(delay)
        raise AssertionError("Unreachable")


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
