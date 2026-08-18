from __future__ import annotations

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ROOT_DIR / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # LLM — Groq (OpenAI-compatible, free tier, fast)
    groq_api_key: str = Field(..., description="Groq API key — get one free at https://console.groq.com/keys")
    groq_base_url: str = Field(default="https://api.groq.com/openai/v1")
    # Optional fallback when Groq hits a rate limit
    openai_api_key: str = Field(default="", description="Optional OpenAI API key used as a rate-limit fallback")
    screen_model: str = Field(default="llama-3.1-8b-instant", description="Cheap model for job-fit screening")
    form_model: str = Field(default="llama-3.3-70b-versatile", description="Model used to write cover letters")

    # Browser
    user_data_dir: Path = Field(
        default=ROOT_DIR / "browser_profile",
        description="Persistent browser profile directory — holds your logged-in Wellfound session",
    )
    headless: bool = Field(default=False, description="Run browser without a visible window (after login is saved)")

    # Search parameters — filled in by setup_wizard.py
    target_titles: list[str] = Field(default_factory=list, description="Job titles you're looking for")
    target_locations: list[str] = Field(default_factory=list, description="Locations you're eligible/willing to work in")

    # Run limits
    max_applications_per_run: int = Field(default=50, ge=1, le=2000)

    # LLM thresholds
    fit_threshold: float = Field(
        default=0.65,
        ge=0.0,
        le=1.0,
        description="Minimum fit score [0,1] required to attempt application",
    )

    # File paths (derived, not from .env)
    @property
    def db_path(self) -> Path:
        return ROOT_DIR / "data" / "jobs.db"

    @property
    def log_path(self) -> Path:
        return ROOT_DIR / "logs" / "agent.log"

    @property
    def profile_path(self) -> Path:
        return ROOT_DIR / "data" / "profile.json"

    @field_validator("target_titles", "target_locations", mode="before")
    @classmethod
    def _split_csv(cls, v: str | list) -> list[str]:
        if isinstance(v, str):
            return [item.strip() for item in v.split(",") if item.strip()]
        return v


settings = Settings()
