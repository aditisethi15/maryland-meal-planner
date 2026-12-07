from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET_KEY = "dev-only-insecure-secret-key-change-me-in-production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://mealplanner:mealplanner@localhost:5432/mealplanner"

    # "nrp" (OpenAI-compatible gateway) or "anthropic".
    llm_provider: str = "nrp"
    llm_model: str = "gpt-oss"
    llm_timeout: int = 180

    nrp_api_key: str | None = None
    nrp_base_url: str = "https://ellm.nrp-nautilus.io/v1"
    # Reasoning effort for reasoning models on the gateway (gpt-oss: low/medium/high).
    # Most of a plan's time is the model thinking on each turn; "low" is much faster and the
    # verifier still catches its mistakes. Blank = don't send it (for models that reject it).
    nrp_reasoning_effort: str = "low"

    anthropic_api_key: str | None = None
    llm_effort: str = "medium"
    # Server-side refusal fallbacks (Claude API only). Turn off if your key/proxy rejects betas.
    llm_server_fallbacks: bool = True

    # How many times the agent may submit a plan before we give up and show the closest one.
    plan_max_submissions: int = 3
    plan_max_turns: int = 10

    # Daily menu scraping (python -m app.scraper.daily). Times are in the dining halls' time zone.
    scrape_time: str = "06:00"
    scrape_timezone: str = "America/New_York"
    scrape_days_ahead: int = Field(2, ge=0, le=7)
    scrape_retry_minutes: int = Field(60, ge=1)
    scrape_max_retries: int = Field(3, ge=0)

    cors_origins: str = "http://localhost:5173"

    # Signs session cookies. The default only exists so local dev and tests start;
    # main.py refuses to start with it when ENVIRONMENT=production.
    secret_key: str = DEV_SECRET_KEY
    environment: str = "development"
    session_hours: int = 24 * 7
    # Send the session cookie only over HTTPS. Turn on in deployment.
    cookie_secure: bool = False
    # Password for the seeded demo account (demo@terpmail.umd.edu).
    demo_password: str = "terrapin-demo"

    # Directory of the built frontend (frontend/dist). Set in the production image so one
    # service serves both the UI and /api; unset in development, where Vite serves the UI.
    static_dir: str | None = None

    @field_validator("database_url", mode="before")
    @classmethod
    def _use_psycopg_driver(cls, value):
        # Hosts such as Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver.
        if isinstance(value, str):
            for prefix in ("postgres://", "postgresql://"):
                if value.startswith(prefix):
                    return "postgresql+psycopg://" + value[len(prefix):]
        return value

    @field_validator("secret_key", "demo_password", mode="before")
    @classmethod
    def _blank_means_default(cls, value, info):
        # `SECRET_KEY=` copied from .env.example should mean "unset", not an empty signing key.
        if value is None or (isinstance(value, str) and not value.strip()):
            return cls.model_fields[info.field_name].default
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
