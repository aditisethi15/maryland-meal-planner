from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://mealplanner:mealplanner@localhost:5432/mealplanner"

    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"
    # Server-side refusal fallbacks (Claude API only). Turn off if your key/proxy rejects betas.
    llm_server_fallbacks: bool = True

    # How many times the agent may submit a plan before we give up and show the closest one.
    plan_max_submissions: int = 3
    plan_max_turns: int = 14

    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
