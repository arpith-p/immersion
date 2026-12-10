from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict

_DEV_SECRET = "dev-only-insecure-secret-change-me"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ARCHVISTA_", env_file=".env", extra="ignore")

    env: str = "development"
    secret_key: str = _DEV_SECRET
    database_url: str = "sqlite:///./archvista.db"
    access_token_minutes: int = 60
    storage_dir: str = "./storage/data"
    max_upload_mb: int = 25
    cors_origins: str = "http://localhost:3000"
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.env == "production"

    def validate_for_runtime(self) -> None:
        if self.is_production and self.secret_key == _DEV_SECRET:
            raise RuntimeError("ARCHVISTA_SECRET_KEY must be set in production")


@lru_cache
def get_settings() -> Settings:
    return Settings()
