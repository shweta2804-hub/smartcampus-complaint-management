"""Environment-driven application settings.

Everything here is read from environment variables (or a local .env file).
Naming and behaviour follow ARCHITECTURE.md section 6.4: switching storage or
queue provider is a configuration change, never a code change.
"""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Sentinel used as the development default secret. Any environment that claims
# APP_ENV=production must override JWT_SECRET_KEY or refuse to boot.
INSECURE_DEV_JWT_SECRET = "dev-only-insecure-secret-do-not-use-in-production"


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

    # --- Queue (Phase 12) ---
    redis_url: str = "redis://localhost:6379/0"
    queue_provider: str = "redis"  # redis (Semester 1) | sqs (Semester 2)
    worker_max_attempts: int = 3
    worker_poll_interval_seconds: int = 5
    # Phase 11 automatic escalation: the worker enqueues one
    # `sla_escalation_sweep` job every N seconds (see app/worker/worker.py).
    # 0 disables the automatic trigger — the explicit ADMIN endpoints
    # (POST /sla-rules/run-escalation-pass, POST /complaints/{id}/escalate)
    # keep working regardless.
    sla_escalation_interval_seconds: int = 60

    # --- Object storage (Phase 6) ---
    storage_provider: str = "local"  # local (development) | s3 (cloud)
    storage_bucket: str = "smartcampus-uploads"
    storage_region: str = ""
    # LocalStorage root directory (development; `uploads/` is git-ignored).
    storage_dir: str = "uploads"
    # Per-file attachment cap enforced by the API before storage is touched.
    upload_max_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    # S3-compatible endpoint (MinIO in dev, AWS in the cloud). Empty = AWS default.
    storage_endpoint_url: str = ""
    # S3/MinIO credentials (optional). Empty = boto3's normal credential chain —
    # never hardcode real credentials in the repository.
    storage_access_key: str = ""
    storage_secret_key: str = ""

    # --- Email / notifications ---
    email_provider: str = "console"  # console | smtp | http

    # --- Security / CORS ---
    cors_origins: str = "http://localhost:5173"

    # --- Security hardening (Phase 19) ---
    # Adds nosniff / DENY / referrer / permissions headers to every response
    # (plus HSTS + CSP when APP_ENV=production — see core/security_headers.py).
    security_headers_enabled: bool = True
    # Sliding-window limit for the credential endpoints (login/register/refresh)
    # per client IP and per minute. 0 disables the limiter (the test suite sets
    # 0 so a fast run cannot throttle itself).
    auth_rate_limit_per_minute: int = 60

    # --- Authentication / JWT (Phase 3) ---
    jwt_secret_key: str = INSECURE_DEV_JWT_SECRET
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7

    # --- Smart Engine: duplicate detection (Phase 10) ---
    # A new complaint is flagged a duplicate when token-Jaccard similarity to
    # the best matching existing (non-terminal) complaint meets this threshold.
    duplicate_similarity_threshold: float = 0.55

    @model_validator(mode="after")
    def _refuse_insecure_jwt_secret_in_production(self) -> "Settings":
        """Production must inject a real JWT secret via the environment."""
        if self.app_env == "production" and self.jwt_secret_key == INSECURE_DEV_JWT_SECRET:
            raise ValueError(
                "JWT_SECRET_KEY must be provided via environment variables when "
                "APP_ENV=production (the development default is not allowed)."
            )
        return self

    @model_validator(mode="after")
    def _refuse_wildcard_cors_origin(self) -> "Settings":
        """A wildcard CORS origin must never ship (Phase 19).

        The API answers with ``Access-Control-Allow-Credentials: true``, so a
        ``*`` origin would let *any* website call the API with the visitor's
        credentials. Explicit origins only.
        """
        if "*" in self.cors_origins_list:
            raise ValueError(
                "CORS_ORIGINS must list explicit origins (e.g. "
                "https://complaints.example.edu); '*' is not allowed because "
                "the API allows credentialed requests."
            )
        return self

    @property
    def api_docs_enabled(self) -> bool:
        """Interactive docs + OpenAPI schema are development-only (Phase 19).

        Production hides them so the full API surface is not published to
        anonymous callers; the endpoints themselves are unaffected.
        """
        return self.app_env != "production"

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse the comma-separated CORS origin list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance (env read once per process)."""
    return Settings()


settings = get_settings()