"""Environment-driven application settings.

Everything here is read from environment variables (or a local .env file).
Naming and behaviour follow ARCHITECTURE.md section 6.4: switching storage or
queue provider is a configuration change, never a code change.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global settings. Field names map to UPPER_CASE environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Application ---
    app_name: str = "SmartCampus API"
    app_env: str = "development"  # development | staging | production
    api_v1_prefix: str = "/api/v1"
    version: str = "0.1.0"

    # --- Database (standard PostgreSQL; provider independent) ---
    database_url: str = (
        "postgresql+psycopg://smartcampus:smartcampus@localhost:5432/smartcampus"
    )

    # --- Queue ---
    redis_url: str = "redis://localhost:6379/0"
    queue_provider: str = "redis"  # redis (Semester 1) | sqs (Semester 2)

    # --- Object storage ---
    storage_provider: str = "local"  # local (development) | s3 (cloud)
    storage_bucket: str = "smartcampus-uploads"
    storage_region: str = ""

    # --- Email / notifications ---
    email_provider: str = "console"  # console | smtp | http

    # --- Security / CORS ---
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse the comma-separated CORS origin list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (env read once per process)."""
    return Settings()


settings = get_settings()