from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_name: str = "Sushi Backend"
    app_env: str = "dev"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/sushi"
    redis_url: str = "redis://localhost:6379/0"

    bot_token: str = ""
    payment_provider_token: str = ""
    kaspi_payment_url: str = ""
    kaspi_webhook_secret: str = ""
    kaspi_webhook_hmac_secret: str = ""
    public_base_url: str = ""
    support_contact: str = "@sushi_support"


settings = Settings()
