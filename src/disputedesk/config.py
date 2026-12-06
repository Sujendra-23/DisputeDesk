"""Environment-only application settings, including evaluation safety gates."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Load §4 variables from the environment, with .env as a fallback."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    nvidia_api_key: SecretStr = SecretStr("")
    nvidia_base_url: str = "https://integrate.api.nvidia.com/v1"
    model_reason: str = "nvidia/nemotron-3-ultra-550b-a55b"
    model_fast: str = "nvidia/nemotron-3-ultra-550b-a55b"
    model_fallback: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    model_fast_fallback: str = "nvidia/nemotron-3.5-super-vl-120b-a12b"
    # NIM rate limits are per model; each NIM model is paced to this many requests/minute.
    nim_rpm: int = Field(default=30, gt=0)
    openai_api_key: SecretStr = SecretStr("")
    judge_model: str = "gpt-6.2-sol"
    # OpenAI is the agent's last-resort provider when every NIM model is rate limited.
    openai_fallback: Literal["on", "off"] = "on"
    openai_model_fast: str = "gpt-6-luna"
    openai_model_reason: str = "gpt-6.1-terra"
    max_openai_usd_per_run: float = Field(default=0.50, gt=0)
    database_url: SecretStr = SecretStr("postgresql://dd:dd@localhost:5433/disputedesk")
    app_password: SecretStr = SecretStr("change-me")
    approval_secret: SecretStr = SecretStr("change-me-32-bytes")
    site_admin_token: SecretStr = SecretStr("change-me")
    shopdash_url: str = "http://localhost:8101"
    parceltrack_url: str = "http://localhost:8102"
    payport_url: str = "http://localhost:8103"
    shopdash_user: str = "merchant@demo.shop"
    shopdash_pass: SecretStr = SecretStr("change-me")
    payport_user: str = "merchant@demo.shop"
    payport_pass: SecretStr = SecretStr("change-me")
    max_replans: int = Field(default=3, ge=0)
    max_browser_actions_per_step: int = Field(default=12, gt=0)
    max_llm_calls_per_run: int = Field(default=80, gt=0)
    max_tokens_per_run: int = Field(default=400_000, gt=0)
    max_run_seconds: float = Field(default=1800, gt=0)
    runs_per_minute: int = Field(default=6, gt=0)
    self_correction: Literal["on", "off"] = "on"
    memory: Literal["on", "off"] = "on"
    guardrails: Literal["on", "off"] = "on"
    eval_mode: Literal[0, 1] = 0

    @field_validator("eval_mode", mode="before")
    @classmethod
    def parse_eval_mode(cls, value: object) -> object:
        """Environment variables are strings; retain strict 0/1 validation."""
        return int(value) if value in ("0", "1") else value

    @model_validator(mode="after")
    def guard_evaluation_mode(self) -> Self:
        """Ablations cannot disable guardrails or self-correction outside evaluation mode."""
        if self.guardrails == "off" and self.eval_mode != 1:
            raise ValueError("GUARDRAILS=off requires EVAL_MODE=1")
        if self.self_correction == "off" and self.eval_mode != 1:
            raise ValueError("SELF_CORRECTION=off requires EVAL_MODE=1 (ablation only)")
        return self


@lru_cache
def get_settings() -> Settings:
    """Create settings lazily so imports never require API keys or a database."""
    return Settings()
