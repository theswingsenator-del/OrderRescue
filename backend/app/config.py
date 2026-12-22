"""Application configuration loaded from environment variables."""

import re

from pydantic import model_validator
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

    @model_validator(mode="after")
    def _fix_asyncpg_ssl(self) -> "Settings":
        """asyncpg cannot parse sslmode/channel_binding — strip them."""
        url = self.database_url
        if "asyncpg" in url and ("sslmode=" in url or "channel_binding=" in url):
            url = re.sub(r"[?&]sslmode=[^&]*", "", url)
            url = re.sub(r"[?&]channel_binding=[^&]*", "", url)
            url = url.rstrip("?&")
            self.database_url = url
        return self

    @property
    def async_needs_ssl(self) -> bool:
        return "neon.tech" in self.database_url or "neon" in self.database_url


settings = Settings()
