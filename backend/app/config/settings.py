from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    """Configurações de execução compartilhadas pelas camadas do backend.

    A API e as integrações externas podem usar estas configurações. O serviço
    de negócio usa o provedor simulado por padrão, para que o desenvolvimento
    local não exija credenciais externas.
    """

    app_env: str = "development"
    api_v1_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://localhost:8080"

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.6-flash"
    nutrition_provider: str = "mock"
    multiagent_timeout_seconds: float = Field(default=30.0, gt=0, le=120, allow_inf_nan=False)
    multiagent_max_retries: int = Field(default=2, ge=0, le=10)
    analysis_flow_version: str = "multiagent-v1"
    database_url: str | None = None
    analysis_prompt_version: str = "v0008"
    jwt_secret_key: str | None = None
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 30
    password_reset_token_expire_minutes: int = 20
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_sender: str | None = None
    smtp_use_ssl: bool = False
    password_reset_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
