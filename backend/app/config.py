"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Postgres
    database_url: str = "postgresql+asyncpg://orderrescue:orderrescue@localhost:5432/orderrescue"
    database_url_sync: str = "postgresql://orderrescue:orderrescue@localhost:5432/orderrescue"

    # Paystack webhook verification
    paystack_secret: str = "sk_test_orderrescue_demo_secret_key"

    # Admin key for the simulate button
    admin_key: str = "orderrescue-admin-dev"

    # LLM (stage 2)
    openai_api_key: str = ""
    gemini_api_key: str = ""
    llm_provider: str = "openai"  # "openai" or "gemini"
    llm_model: str = "gpt-4o-mini"
    llm_max_tokens: int = 1500
    llm_cost_limit_usd: float = 0.50  # per run

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}


settings = Settings()
