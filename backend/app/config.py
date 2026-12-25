from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @field_validator("database_url")
    @classmethod
    def use_psycopg3_for_postgres(cls, value: str) -> str:
        if value.startswith("postgres://"):
            return "postgresql+psycopg://" + value.removeprefix("postgres://")
        if value.startswith("postgresql://"):
            return "postgresql+psycopg://" + value.removeprefix("postgresql://")
        return value

    @field_validator("razorpay_key_id")
    @classmethod
    def allow_test_mode_only(cls, value: str | None) -> str | None:
        if value and not value.startswith("rzp_test_"):
            raise ValueError("Only Razorpay Test Mode key IDs (rzp_test_...) are supported")
        return value

    database_url: str = "sqlite:///./twiggy.db"
    jwt_secret: str = "development-only-change-me-before-deploying"
    jwt_algorithm: str = "HS256"
    access_token_minutes: int = 60 * 24
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    admin_api_token: str | None = None
    cors_origins: str = "http://localhost:3000"
    evaluation_city: str = "Bengaluru"
    razorpay_key_id: str | None = None
    razorpay_key_secret: str | None = None
    razorpay_webhook_secret: str | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
